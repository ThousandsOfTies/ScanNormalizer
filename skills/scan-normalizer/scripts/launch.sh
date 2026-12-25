#!/bin/sh
# Call with sh so a GitHub skill install does not need to preserve mode bits.
set -eu
here=$(CDPATH= cd -P "$(dirname "$0")" && pwd)
root=${SCAN_NORMALIZER_HOME:-"$HOME/.cache/scan-normalizer"}
runtime=$root/python
run() {
    interpreter=$1
    shift
    exec "$interpreter" -I -B -X utf8 "$here/bootstrap.py" "$@"
}

for exe in "$runtime"/cpython-3.11.*/bin/python3.11 python3.11 python3 python; do
    if "$exe" -I -c 'import sys, venv, ensurepip; sys.exit(sys.version_info[:2] != (3,11))' 2>/dev/null; then
        run "$exe" "$@"
    fi
done

case "$(uname -s):$(uname -m)" in
    Darwin:arm64)
        target=aarch64-apple-darwin
        expected=9f29a3f22aff771cb5695eb5e3f77e359177e6d09ea0278b0aa3928ec6b63fb1 ;;
    Darwin:x86_64)
        target=x86_64-apple-darwin
        expected=07fdb9ee2c47f75a690aa112499a47795d16f4d4c6003e1fb039d129a7f75f45 ;;
    Linux:aarch64|Linux:arm64)
        target=aarch64-unknown-linux-musl
        expected=b2e6fd5c9810c7a510850c23d53b673c46c38cbdf88c20c20a4e2f2fcc6c699c ;;
    Linux:x86_64)
        target=x86_64-unknown-linux-musl
        expected=faea6f7a44be208b108a0356a889cad02491e558920276c8622cf8c9d2caca08 ;;
    *) echo 'Install Python 3.11 with venv on this platform.' >&2; exit 2 ;;
esac

echo 'ScanNormalizer: downloading verified uv and private Python 3.11...' >&2
work=$(mktemp -d)
trap 'rm -f "$work/uv.tar.gz" "$work/uv-$target/uv"; rmdir "$work/uv-$target" "$work" 2>/dev/null || true' EXIT
url="https://github.com/astral-sh/uv/releases/download/0.14.0/uv-$target.tar.gz"
curl --proto '=https' --proto-redir '=https' -fsSL "$url" -o "$work/uv.tar.gz"
if command -v sha256sum >/dev/null 2>&1; then
    digest=$(sha256sum "$work/uv.tar.gz")
else
    digest=$(shasum -a 256 "$work/uv.tar.gz")
fi
if [ "${digest%% *}" != "$expected" ]; then
    echo 'ScanNormalizer: uv SHA-256 mismatch' >&2
    exit 2
fi
tar -xzf "$work/uv.tar.gz" -C "$work" "uv-$target/uv"
"$work/uv-$target/uv" --no-config python install --no-bin --install-dir "$runtime" 3.11
for exe in "$runtime"/cpython-3.11.*/bin/python3.11; do
    if [ -x "$exe" ]; then
        "$exe" -I -B -X utf8 "$here/bootstrap.py" "$@"
        exit $?
    fi
done
echo 'ScanNormalizer: private Python 3.11 not found.' >&2
exit 2
