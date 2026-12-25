"""Step 2: 2D tilt and page-curvature (spine curl) dewarping.

Model:
    dy(u, v) = P(u) + v * Q(u)
    P(u) = a1*P1(u) + a2*P2(u) + a3*P3(u)   (global tilt + bow/curl)
    Q(u) = b1*P1(u) + b2*P2(u) + b3*P3(u)   (vertical foreshortening / trapezoid toward spine)
where P1..P3 are orthogonal Legendre polynomials on [-1, 1].
See references/troubleshooting.md for design details and tuning knobs.
"""

from __future__ import annotations

import shutil

import numpy as np
from PIL import Image

from .imageutil import is_color_image, jpeg_save_kwargs

ANALYSIS_SCALE = 4
RIDGE_STEP_X = 4
MAX_LINE_SLOPE = 0.025      # Reject steep diagonal diagram lines (> ~1.4 deg)
SLOPE_OUTLIER = 0.015       # Reject chains deviating from page median slope
MAX_SAG_PX = 45.0           # Reject circular/curved graphic arcs
THETA_CLAMP = 55.0
DISPLACEMENT_CLAMP = 75.0
NEGLIGIBLE_PX = 0.20        # Copy verbatim if max shift is below this
MESH_NX, MESH_NY = 24, 30
PAD_PX = 64


def blur1d_axis(arr: np.ndarray, sigma: float, axis: int) -> np.ndarray:
    r = int(np.ceil(3.0 * sigma))
    x = np.arange(-r, r + 1, dtype=np.float32)
    k = np.exp(-0.5 * (x / sigma) ** 2)
    k /= k.sum()
    pad_width = [(0, 0)] * arr.ndim
    pad_width[axis] = (r, r)
    padded = np.pad(arr, pad_width, mode="edge")
    out = np.zeros_like(arr, dtype=np.float32)
    h, w = arr.shape
    if axis == 1:
        for i, wi in enumerate(k):
            out += wi * padded[:, i:i + w]
    else:
        for i, wi in enumerate(k):
            out += wi * padded[i:i + h, :]
    return out


def trace_ridges(
    field: np.ndarray,
    prom: np.ndarray,
    scale: int,
    w0: int,
    min_val: float,
    min_prom: float,
    min_span_frac: float,
):
    f_sub = field[:, ::RIDGE_STEP_X]
    p_sub = prom[:, ::RIDGE_STEP_X]
    ridge = (
        (f_sub[1:-1, :] > f_sub[:-2, :])
        & (f_sub[1:-1, :] >= f_sub[2:, :])
        & (f_sub[1:-1, :] > min_val)
        & (p_sub[1:-1, :] > min_prom)
    )
    hr, wr = ridge.shape
    visited = np.zeros_like(ridge, dtype=bool)
    col_ys = [np.where(ridge[:, cx])[0].tolist() for cx in range(wr)]

    chains = []
    min_pts = max(10, int(min_span_frac * wr * 0.65))
    for cx0 in range(wr):
        for ys0 in col_ys[cx0]:
            if visited[ys0, cx0]:
                continue
            px, py, pw = [], [], []
            cy, cx = ys0, cx0
            visited[cy, cx] = True
            while True:
                by = cy + 1
                cm, c0, cp = float(f_sub[by - 1, cx]), float(f_sub[by, cx]), float(f_sub[by + 1, cx])
                denom = cm - 2.0 * c0 + cp
                sub = 0.5 * (cm - cp) / denom if abs(denom) > 1e-6 else 0.0
                px.append((cx * RIDGE_STEP_X + 0.5) * scale)
                py.append((by + sub + 0.5) * scale)
                pw.append(float(p_sub[by, cx]))

                found = False
                for dx in (1, 2, 3):
                    nx = cx + dx
                    if nx >= wr:
                        break
                    best_ny, best_d = -1, 999
                    for cand in col_ys[nx]:
                        d = abs(cand - cy)
                        if d <= dx and not visited[cand, nx] and d < best_d:
                            best_d, best_ny = d, cand
                    if best_ny >= 0:
                        visited[best_ny, nx] = True
                        cy, cx = best_ny, nx
                        found = True
                        break
                if not found:
                    break

            if len(px) >= min_pts and (px[-1] - px[0]) >= min_span_frac * w0:
                chains.append((np.array(px), np.array(py), np.array(pw)))
    return chains


def detect_vertical_rule_slope(ink_small: np.ndarray, scale: int, h0: int):
    v_blur = blur1d_axis(blur1d_axis(ink_small, 14.0, axis=0), 0.9, axis=1)
    v_prom = v_blur - blur1d_axis(v_blur, 8.0, axis=1)
    chains_t = trace_ridges(v_blur.T, v_prom.T, scale, h0, min_val=8.0, min_prom=5.0, min_span_frac=0.15)
    slopes, weights = [], []
    for py, px, pw in chains_t:
        if len(py) < 10:
            continue
        c1 = np.polyfit(py, px, 1)
        rms = float(np.sqrt(np.mean((px - np.polyval(c1, py)) ** 2)))
        if rms <= 1.8 and abs(c1[0]) <= 0.03:
            slopes.append(float(c1[0]))
            weights.append(float(np.sum(pw)) * (py[-1] - py[0]) / (rms + 0.5))
    if not slopes:
        return None, 0.0
    slopes, weights = np.array(slopes), np.array(weights)
    inl = np.abs(slopes - np.median(slopes)) < 0.004
    if inl.sum() == 0:
        return float(np.median(slopes)), float(weights.sum())
    return float(np.average(slopes[inl], weights=weights[inl])), float(weights[inl].sum())


def legendre_basis(u: np.ndarray):
    return u, 0.5 * (3.0 * u ** 2 - 1.0), 0.5 * (5.0 * u ** 3 - 3.0 * u)


def estimate_warp(im_gray: Image.Image, safe=False):
    w0, h0 = im_gray.size
    s = ANALYSIS_SCALE
    small = np.asarray(im_gray.resize((w0 // s, h0 // s), Image.Resampling.BOX), dtype=np.float32)
    ink = np.clip(242.0 - small, 0.0, 242.0)

    rule_blur = blur1d_axis(blur1d_axis(ink, 14.0, axis=1), 0.9, axis=0)
    rule_prom = rule_blur - blur1d_axis(rule_blur, 8.0, axis=0)
    rules = trace_ridges(rule_blur, rule_prom, s, w0, 6.0, 4.0, 0.22)
    text_blur = blur1d_axis(blur1d_axis(ink, 16.0, axis=1), 3.8, axis=0)
    text_prom = text_blur - blur1d_axis(text_blur, 11.0, axis=0)
    texts = trace_ridges(text_blur, text_prom, s, w0, 10.0, 3.0, 0.20)

    candidates = []
    for kind, wmul, lst in (("rule", 4.5, rules), ("text", 1.0, texts)):
        for px, py, pw in lst:
            if len(px) < 10:
                continue
            slope = np.polyfit(px, py, 1)[0]
            if abs(slope) > MAX_LINE_SLOPE:
                continue
            c2 = np.polyfit(px, py, 2)
            if abs(c2[0]) * (0.5 * (px[-1] - px[0])) ** 2 > MAX_SAG_PX:
                continue
            res = py - np.polyval(c2, px)
            mad = float(np.median(np.abs(res))) + 1e-3
            inl = np.abs(res) <= max(3.5 * 1.4826 * mad, 4.0)
            if inl.sum() < 10:
                continue
            rms = float(np.sqrt(np.mean(res[inl] ** 2)))
            if rms <= (2.0 if kind == "rule" else 4.5):
                candidates.append((float(slope), wmul, px[inl], py[inl], pw[inl], rms))

    if not candidates:
        return np.zeros(6), 0.0, 0, 0.0, 0.0
    med_slope = float(np.median([c[0] for c in candidates]))
    chains = [c[1:] for c in candidates if abs(c[0] - med_slope) <= SLOPE_OUTLIER]
    if not chains:
        return np.zeros(6), 0.0, 0, 0.0, 0.0

    xs, ys, ws, us, vs = [], [], [], [], []
    for wmul, px, py, pw, rms in chains:
        u = (px - 0.5 * w0) / (0.5 * w0)
        vm = (float(np.mean(py)) - 0.5 * h0) / (0.5 * h0)
        p1, p2, p3 = legendre_basis(u)
        b = np.column_stack([p1, p2, p3, vm * p1, vm * p2, vm * p3])
        w_pt = wmul * np.sqrt(np.clip(pw, 1.0, 100.0)) / (rms + 0.8)
        wn = w_pt / np.sum(w_pt)
        xs.append(b - np.sum(b * wn[:, None], axis=0)[None, :])
        ys.append(py - float(np.sum(py * wn)))
        ws.append(w_pt)
        us += [float(u.min()), float(u.max())]
        vs.append(vm)
    X, Y, W = np.vstack(xs), np.concatenate(ys), np.concatenate(ws)

    n = len(chains)
    u_span = max(us) - min(us)
    v_span = max(vs) - min(vs) if len(vs) > 1 else 0.0
    reg = np.array([0.05, 1.5, 4.0, 0.1, 2.5, 6.0])
    if n < 3 or u_span < 0.45:
        reg[1:] = 1e8
    elif n < 6 or u_span < 0.65:
        reg[2] = 1e6
        reg[3:] = 1e8
    elif v_span < 0.35:
        reg[3:] = 1e8
    elif v_span < 0.50 or n < 10:
        reg[4:] *= 50.0
    reg_m = np.diag(reg)

    wc = W.copy()
    theta = np.zeros(6)
    for _ in range(6):
        sw = np.sqrt(wc)
        Xw = X * sw[:, None]
        theta = np.linalg.solve(Xw.T @ Xw + reg_m, Xw.T @ (Y * sw))
        resid = Y - X @ theta
        sc = max(1.4826 * float(np.median(np.abs(resid))), 1.2)
        wc = W * np.where(np.abs(resid) <= 2 * sc, 1.0, 2 * sc / (np.abs(resid) + 1e-6))
    theta = np.clip(theta, -THETA_CLAMP, THETA_CLAMP)
    pre = float(np.sqrt(np.average(Y ** 2, weights=wc)))
    post = float(np.sqrt(np.average((Y - X @ theta) ** 2, weights=wc)))

    if safe:
        # Compare the fitted surface with pure tilt using the same robust
        # weights. Reject a curve supported only by a few lines or a small area.
        a = X[:, 0]
        tilt = float(np.dot(wc*a, Y) / (np.dot(wc*a, a) + .05))
        flat = float(np.sqrt(np.average((Y - tilt*a)**2, weights=wc)))
        if n < 6 or u_span < .65 or v_span < .35 or flat-post < max(.35, .15*flat):
            theta[:] = 0
            theta[0] = np.clip(tilt, -THETA_CLAMP, THETA_CLAMP)
            post = float(np.sqrt(np.average((Y - theta[0]*a)**2, weights=wc)))
        if n < 3 or pre-post < max(.15, .05*pre) or np.max(np.abs(theta)) >= THETA_CLAMP:
            return np.zeros(6), 0.0, n, pre, pre

    c1 = -theta[0] * (h0 / w0)
    v_slope, v_weight = detect_vertical_rule_slope(ink, s, h0)
    if v_slope is not None and v_weight > 2000.0:
        c1_meas = v_slope * 0.5 * h0
        if abs(c1_meas - c1) < 18.0:
            alpha = min(0.60, v_weight / (v_weight + 15000.0))
            c1 = (1 - alpha) * c1 + alpha * c1_meas
    return theta, float(c1), n, pre, post


def source_coords(X, Y, w0, h0, theta, c1):
    u = (X - 0.5 * w0) / (0.5 * w0)
    v = (Y - 0.5 * h0) / (0.5 * h0)
    p1, p2, p3 = legendre_basis(u)
    a1, a2, a3, b1, b2, b3 = theta
    q = b1 * p1 + b2 * p2 + b3 * p3
    dy = a1 * p1 + a2 * p2 + a3 * p3 + v * q
    dx = c1 * v + 0.5 * (w0 / h0) * (u * q - b1 / 3.0)
    dx = np.clip(dx, -DISPLACEMENT_CLAMP, DISPLACEMENT_CLAMP)
    dy = np.clip(dy, -DISPLACEMENT_CLAMP, DISPLACEMENT_CLAMP)
    return X + dx, Y + dy


def warp_image(im: Image.Image, theta, c1) -> Image.Image:
    w0, h0 = im.size
    gray = im.convert("L")
    edge = np.concatenate([
        np.asarray(gray.crop((0, 0, w0, 16))).ravel(),
        np.asarray(gray.crop((0, h0 - 16, w0, h0))).ravel(),
    ])
    bg = int(min(255, max(240, np.median(edge))))
    fill = bg if im.mode == "L" else tuple([bg] * len(im.getbands()))

    padded = Image.new(im.mode, (w0 + 2 * PAD_PX, h0 + 2 * PAD_PX), color=fill)
    padded.paste(im, (PAD_PX, PAD_PX))
    xs = np.linspace(0, w0, MESH_NX + 1)
    ys = np.linspace(0, h0, MESH_NY + 1)
    gx, gy = np.meshgrid(xs, ys)
    sx, sy = source_coords(gx, gy, w0, h0, theta, c1)
    sx += PAD_PX
    sy += PAD_PX

    mesh = []
    for iy in range(MESH_NY):
        for ix in range(MESH_NX):
            box = (int(round(xs[ix])), int(round(ys[iy])), int(round(xs[ix + 1])), int(round(ys[iy + 1])))
            quad = (
                sx[iy, ix], sy[iy, ix],
                sx[iy + 1, ix], sy[iy + 1, ix],
                sx[iy + 1, ix + 1], sy[iy + 1, ix + 1],
                sx[iy, ix + 1], sy[iy, ix + 1],
            )
            mesh.append((box, tuple(float(q) for q in quad)))
    return padded.transform(
        (w0, h0), Image.Transform.MESH, mesh,
        resample=Image.Resampling.BICUBIC, fillcolor=fill,
    )


def process_page(src: str, dst: str, jpeg_quality: int = 92, safe=False) -> dict:
    stat = {
        "name": dst.replace("\\", "/").rsplit("/", 1)[-1],
        "status": "",
        "lines": 0,
        "rms_before": 0.0,
        "rms_after": 0.0,
        "tilt_px": 0.0,
        "curve": "",
        "model": "unchanged",
    }
    with Image.open(src) as im:
        im.load()
        if min(im.size) < 64:
            shutil.copy2(src, dst)
            stat["status"] = "small_copy"
            return stat
        if is_color_image(im):
            shutil.copy2(src, dst)
            stat["status"] = "color_copy"
            return stat
        theta, c1, n, pre, post = estimate_warp(im.convert("L"), safe)
        stat.update(
            lines=n,
            rms_before=round(pre, 2),
            rms_after=round(post, 2),
            tilt_px=round(float(theta[0]), 2),
            curve=" ".join(f"{t:.2f}" for t in theta),
        )
        if n == 0 or (float(np.max(np.abs(theta))) < NEGLIGIBLE_PX and abs(c1) < NEGLIGIBLE_PX):
            shutil.copy2(src, dst)
            stat["status"] = "copy_no_change"
            return stat
        stat["model"] = "tilt" if np.max(np.abs(theta[1:])) < NEGLIGIBLE_PX else "curve"
        out = warp_image(im, theta, c1)
        out.save(dst, format="JPEG", **jpeg_save_kwargs(im, jpeg_quality))
    stat["status"] = "dewarped"
    return stat
