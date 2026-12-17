#!/bin/sh
set -e

REPO="dualentry/dualentry-cli"
# The release is a directory: the executable needs the _internal folder beside it.
# The directory goes to $LIB_DIR/dualentry, and $INSTALL_DIR/dualentry links to the executable.
INSTALL_DIR="${INSTALL_DIR:-/usr/local/bin}"
LIB_DIR="${LIB_DIR:-$(dirname "$INSTALL_DIR")/lib}"

get_arch() {
  case "$(uname -m)" in
    x86_64|amd64) echo "x86_64" ;;
    arm64|aarch64) echo "arm64" ;;
    *) echo "Unsupported architecture: $(uname -m)" >&2; exit 1 ;;
  esac
}

get_os() {
  case "$(uname -s)" in
    Darwin) echo "macos" ;;
    Linux) echo "linux" ;;
    *) echo "Unsupported OS: $(uname -s)" >&2; exit 1 ;;
  esac
}

OS=$(get_os)
ARCH=$(get_arch)
TARGET="${OS}-${ARCH}"

if [ "$OS" = "linux" ] && [ "$ARCH" = "arm64" ]; then
  echo "Linux arm64 is not currently supported." >&2
  exit 1
fi

echo "Detecting latest release..."
LATEST=$(curl -s "https://api.github.com/repos/${REPO}/releases/latest" | grep '"tag_name"' | sed 's/.*: "//;s/".*//')

if [ -z "$LATEST" ]; then
  echo "Failed to detect latest release." >&2
  exit 1
fi

URL="https://github.com/${REPO}/releases/download/${LATEST}/dualentry-${TARGET}.tar.gz"
SUDO=""
STAGED=""
TMPDIR_DL=$(mktemp -d)

cleanup() {
  rm -rf "$TMPDIR_DL"
  if [ -n "$STAGED" ]; then $SUDO rm -rf "$STAGED"; fi
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

echo "Downloading dualentry ${LATEST} for ${TARGET}..."
curl -fSL "$URL" -o "$TMPDIR_DL/dualentry.tar.gz"
tar -xzf "$TMPDIR_DL/dualentry.tar.gz" -C "$TMPDIR_DL"

if [ ! -x "$TMPDIR_DL/dualentry/dualentry" ] || [ ! -d "$TMPDIR_DL/dualentry/_internal" ]; then
  echo "Unexpected archive contents in ${URL}" >&2
  exit 1
fi

# Never delete a directory that this script did not install.
if [ -e "$LIB_DIR/dualentry" ] && [ ! -d "$LIB_DIR/dualentry/_internal" ]; then
  echo "${LIB_DIR}/dualentry exists and is not a DualEntry CLI install." >&2
  echo "Move it, or set LIB_DIR to another directory." >&2
  exit 1
fi
if [ -d "$INSTALL_DIR/dualentry" ]; then
  echo "${INSTALL_DIR}/dualentry is a directory. Move it, or set INSTALL_DIR to another directory." >&2
  exit 1
fi

if ! mkdir -p "$INSTALL_DIR" "$LIB_DIR" 2>/dev/null || [ ! -w "$INSTALL_DIR" ] || [ ! -w "$LIB_DIR" ] ||
  { [ -e "$LIB_DIR/dualentry" ] && [ ! -w "$LIB_DIR/dualentry" ]; }; then
  echo "Installing to ${INSTALL_DIR} and ${LIB_DIR} (requires sudo)..."
  SUDO="sudo"
  $SUDO mkdir -p "$INSTALL_DIR" "$LIB_DIR"
fi

# The link target must be absolute.
LIB_DIR=$(CDPATH= cd "$LIB_DIR" && pwd)
DEST="$LIB_DIR/dualentry"

# Copy next to the current version and run the copy first, so a failed upgrade leaves the current version in place.
STAGED="$LIB_DIR/.dualentry.new"
$SUDO rm -rf "$STAGED"
$SUDO cp -R "$TMPDIR_DL/dualentry" "$STAGED"
$SUDO chmod -R a+rX "$STAGED"
if ! VERSION=$("$STAGED/dualentry" --version </dev/null); then
  echo "dualentry ${LATEST} does not run on this system. Nothing was installed." >&2
  exit 1
fi

$SUDO rm -rf "$DEST"
$SUDO mv "$STAGED" "$DEST"
STAGED=""
$SUDO rm -f "$INSTALL_DIR/dualentry"
$SUDO ln -s "$DEST/dualentry" "$INSTALL_DIR/dualentry"

echo "Installed ${VERSION} to ${INSTALL_DIR}/dualentry (files in ${DEST})"
echo "Run 'dualentry --help' to get started."
