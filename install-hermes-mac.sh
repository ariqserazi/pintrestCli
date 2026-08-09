#!/usr/bin/env bash
set -Eeuo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HERMES_ROOT="${HERMES_HOME:-$HOME/.hermes}"
MODEL_NAME="qwen3-64k"
MODELFILE="$PROJECT_DIR/ollama/Modelfile.qwen3-64k"
SKILL_SOURCE="$PROJECT_DIR/hermes/clipsearch-scout/SKILL.md"
SKILL_DIR="$HERMES_ROOT/skills/clipsearch-scout"
LOCAL_DATABASE_URL="sqlite:///$PROJECT_DIR/data/clips.db"
LOCAL_DOWNLOAD_ROOT="$PROJECT_DIR/data/downloads"
CHECK_ONLY=false

usage() {
  cat <<'EOF'
Usage: ./install-hermes-mac.sh [--check]

Installs and configures ClipSearch for Hermes Agent with local Ollama.

  --check  Verify an existing installation without changing anything.
  --help   Show this help.
EOF
}

log() {
  printf '\n==> %s\n' "$1"
}

fail() {
  printf '\nERROR: %s\n' "$1" >&2
  exit 1
}

find_hermes() {
  if command -v hermes >/dev/null 2>&1; then
    command -v hermes
  elif [[ -x "$HOME/.local/bin/hermes" ]]; then
    printf '%s\n' "$HOME/.local/bin/hermes"
  elif [[ -x "$HERMES_ROOT/hermes-agent/venv/bin/hermes" ]]; then
    printf '%s\n' "$HERMES_ROOT/hermes-agent/venv/bin/hermes"
  else
    return 1
  fi
}

find_ollama() {
  if command -v ollama >/dev/null 2>&1; then
    command -v ollama
  elif [[ -x /usr/local/bin/ollama ]]; then
    printf '%s\n' /usr/local/bin/ollama
  elif [[ -x /opt/homebrew/bin/ollama ]]; then
    printf '%s\n' /opt/homebrew/bin/ollama
  elif [[ -x /Applications/Ollama.app/Contents/Resources/ollama ]]; then
    printf '%s\n' /Applications/Ollama.app/Contents/Resources/ollama
  else
    return 1
  fi
}

python_is_compatible() {
  "$1" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' \
    >/dev/null 2>&1
}

find_python() {
  local candidate
  for candidate in \
    "${CLIPSEARCH_PYTHON:-}" \
    python3.11 \
    python3 \
    "$HERMES_ROOT/hermes-agent/venv/bin/python" \
    /opt/homebrew/bin/python3.11 \
    /usr/local/bin/python3.11; do
    [[ -n "$candidate" ]] || continue
    if command -v "$candidate" >/dev/null 2>&1 && python_is_compatible "$candidate"; then
      command -v "$candidate"
      return 0
    fi
    if [[ -x "$candidate" ]] && python_is_compatible "$candidate"; then
      printf '%s\n' "$candidate"
      return 0
    fi
  done
  return 1
}

ollama_ready() {
  curl --silent --fail --max-time 2 http://127.0.0.1:11434/api/tags >/dev/null 2>&1
}

wait_for_ollama() {
  local attempt
  for attempt in {1..30}; do
    if ollama_ready; then
      return 0
    fi
    sleep 1
  done
  return 1
}

check_file() {
  [[ -f "$1" ]] || fail "Required project file is missing: $1"
}

test_hermes_mcp() {
  local output
  output="$("$1" mcp test clipsearch 2>&1)"
  printf '%s\n' "$output"
  grep -q 'Connected' <<<"$output"
}

check_installation() {
  local hermes_bin ollama_bin python_bin failed=false

  log "Checking project files"
  check_file "$PROJECT_DIR/pyproject.toml"
  check_file "$MODELFILE"
  check_file "$SKILL_SOURCE"

  log "Checking required applications"
  if hermes_bin="$(find_hermes)"; then
    printf 'Hermes: %s\n' "$hermes_bin"
  else
    printf 'Hermes: missing\n' >&2
    failed=true
  fi
  if ollama_bin="$(find_ollama)"; then
    printf 'Ollama: %s\n' "$ollama_bin"
  else
    printf 'Ollama: missing\n' >&2
    failed=true
  fi
  if python_bin="$(find_python)"; then
    printf 'Python: %s (%s)\n' "$python_bin" "$("$python_bin" --version 2>&1)"
  else
    printf 'Python 3.10+: missing\n' >&2
    failed=true
  fi

  log "Checking the local ClipSearch installation"
  [[ -x "$PROJECT_DIR/.venv/bin/clipsearch" ]] || {
    printf 'Virtual environment: missing or incomplete\n' >&2
    failed=true
  }
  [[ -f "$SKILL_DIR/SKILL.md" ]] || {
    printf 'Hermes skill: not installed\n' >&2
    failed=true
  }

  if [[ -n "${ollama_bin:-}" ]]; then
    if ollama_ready; then
      printf 'Ollama API: ready\n'
      if "$ollama_bin" show "$MODEL_NAME" >/dev/null 2>&1; then
        printf 'Ollama model: %s\n' "$MODEL_NAME"
      else
        printf 'Ollama model: %s is missing\n' "$MODEL_NAME" >&2
        failed=true
      fi
    else
      printf 'Ollama API: not running\n' >&2
      failed=true
    fi
  fi

  if [[ -n "${hermes_bin:-}" && -x "$PROJECT_DIR/.venv/bin/clipsearch-mcp" ]]; then
    if test_hermes_mcp "$hermes_bin"; then
      printf 'Hermes MCP: ready\n'
    else
      printf 'Hermes MCP: not ready\n' >&2
      failed=true
    fi
  fi

  if [[ "$failed" == true ]]; then
    fail "The installation is incomplete. Run ./install-hermes-mac.sh to repair it."
  fi

  printf '\nClipSearch is ready for Hermes Agent.\n'
}

for argument in "$@"; do
  case "$argument" in
    --check)
      CHECK_ONLY=true
      ;;
    --help|-h)
      usage
      exit 0
      ;;
    *)
      usage >&2
      fail "Unknown option: $argument"
      ;;
  esac
done

[[ "$(uname -s)" == Darwin ]] || fail "This installer is for macOS. Use install-hermes-windows.bat on Windows."

if [[ "$CHECK_ONLY" == true ]]; then
  check_installation
  exit 0
fi

check_file "$PROJECT_DIR/pyproject.toml"
check_file "$MODELFILE"
check_file "$SKILL_SOURCE"
command -v curl >/dev/null 2>&1 || fail "curl is required."

log "Installing Hermes Agent when needed"
if ! HERMES_BIN="$(find_hermes)"; then
  curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash
  export PATH="$HOME/.local/bin:$PATH"
  HERMES_BIN="$(find_hermes)" || fail "Hermes installed but its command was not found. Open a new Terminal and rerun this script."
else
  printf 'Using %s\n' "$HERMES_BIN"
fi

log "Installing Ollama when needed"
if ! OLLAMA_BIN="$(find_ollama)"; then
  if command -v brew >/dev/null 2>&1; then
    brew install ollama
    OLLAMA_BIN="$(find_ollama)" || fail "Homebrew installed Ollama but its command was not found."
  else
    fail "Ollama is missing and Homebrew is unavailable. Install Ollama from https://ollama.com/download/mac, then rerun this script."
  fi
else
  printf 'Using %s\n' "$OLLAMA_BIN"
fi

log "Selecting Python 3.10 or newer"
if ! PYTHON_BIN="$(find_python)"; then
  if command -v brew >/dev/null 2>&1; then
    brew install python@3.11
    PYTHON_BIN="$(find_python)" || fail "Python installed but a compatible command was not found."
  else
    fail "Python 3.10 or newer is required. Install Python 3.11 and rerun this script."
  fi
fi
printf 'Using %s (%s)\n' "$PYTHON_BIN" "$("$PYTHON_BIN" --version 2>&1)"

log "Creating the ClipSearch Python environment"
cd "$PROJECT_DIR"
if [[ ! -x "$PROJECT_DIR/.venv/bin/python" ]]; then
  "$PYTHON_BIN" -m venv "$PROJECT_DIR/.venv"
fi
VENV_PYTHON="$PROJECT_DIR/.venv/bin/python"
"$VENV_PYTHON" -m pip install --upgrade pip setuptools wheel
"$VENV_PYTHON" -m pip install --editable "${PROJECT_DIR}[hermes]"

mkdir -p "$PROJECT_DIR/data"

log "Starting Ollama"
if ! ollama_ready; then
  if command -v brew >/dev/null 2>&1 && brew list --formula ollama >/dev/null 2>&1; then
    brew services start ollama >/dev/null
  elif [[ -d /Applications/Ollama.app ]]; then
    open -a Ollama
  else
    nohup "$OLLAMA_BIN" serve >"${TMPDIR:-/tmp}/clipsearch-ollama.log" 2>&1 &
  fi
  wait_for_ollama || fail "Ollama did not start within 30 seconds. Start Ollama manually and rerun this script."
fi
printf 'Ollama is ready at http://127.0.0.1:11434\n'

log "Creating the $MODEL_NAME Ollama model"
"$OLLAMA_BIN" pull qwen3:4b-instruct
"$OLLAMA_BIN" create "$MODEL_NAME" --file "$MODELFILE"

log "Installing the ClipSearch Hermes skill"
mkdir -p "$SKILL_DIR"
cp "$SKILL_SOURCE" "$SKILL_DIR/SKILL.md"

log "Configuring Hermes to use local Ollama"
"$HERMES_BIN" config set model.provider custom
"$HERMES_BIN" config set model.base_url http://127.0.0.1:11434/v1
"$HERMES_BIN" config set model.default "$MODEL_NAME"
"$HERMES_BIN" config set model.api_key ollama
"$HERMES_BIN" config set model.context_length 65536
"$HERMES_BIN" config set tools.tool_search.enabled auto

log "Registering the ClipSearch MCP server"
"$HERMES_BIN" mcp remove clipsearch >/dev/null 2>&1 || true
printf 'y\n' | "$HERMES_BIN" mcp add clipsearch \
  --command "$PROJECT_DIR/.venv/bin/clipsearch-mcp" \
  --connect-timeout 30 \
  --env \
    "PATH=$PROJECT_DIR/.venv/bin:$PATH" \
    "PYTHONUNBUFFERED=1" \
    "DATABASE_URL=$LOCAL_DATABASE_URL" \
    "DOWNLOAD_ROOT=$LOCAL_DOWNLOAD_ROOT" \
    "OLLAMA_BASE_URL=http://127.0.0.1:11434" \
    "OLLAMA_MODEL=$MODEL_NAME"

log "Verifying ClipSearch"
env \
  "DATABASE_URL=$LOCAL_DATABASE_URL" \
  "DOWNLOAD_ROOT=$LOCAL_DOWNLOAD_ROOT" \
  "OLLAMA_BASE_URL=http://127.0.0.1:11434" \
  "OLLAMA_MODEL=$MODEL_NAME" \
  "$PROJECT_DIR/.venv/bin/clipsearch" doctor
test_hermes_mcp "$HERMES_BIN" || fail "Hermes saved the MCP registration but could not reconnect to ClipSearch."

cat <<EOF

Installation complete.

Restart Hermes Desktop or begin a new session, then try:
  Find four images of abandoned Japanese shopping malls. Use ClipSearch and
  show previews with original source links. Do not download anything.

Run this health check at any time:
  $PROJECT_DIR/install-hermes-mac.sh --check
EOF
