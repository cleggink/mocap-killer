#!/usr/bin/env bash
# RGB MoCap - Linux installer for the source release.
#
# Builds the pinned Python runtimes the app launches its workers with. Model
# weights are NOT downloaded here: they carry their own licences and are
# listed (with sizes, hashes and sources) in MODELS.md. The app's Model
# Manager downloads the public ones and imports the gated ones.
#
#   ./install.sh                     build shared + exmr + flow + htd, then verify
#   ./install.sh --check             report prerequisites and current state, no writes
#   ./install.sh --dry-run           print the exact commands without running them
#   ./install.sh --only shared,exmr  build a subset (shared is required by flow/htd)
#   ./install.sh --torch-backend rocm|cu128|cu126|cu121|cpu
#   ./install.sh --assets            also fetch the pinned third-party source assets
#   ./install.sh --skip-assets       runtimes only
#
# Notes that matter if you edit this file:
#  * requirements/*.txt are complete pin lists, so packages are installed with
#    --no-deps. That also stops uv resolving a CUDA torch into the flow overlay,
#    which then shadows the vendor torch in the base runtime.
#  * torch/torchvision lines are filtered out of the pin lists and installed
#    from the vendor index instead.
#  * chumpy 0.70 has no wheel; it needs --no-build-isolation after setuptools is
#    present, and a failure there aborts the whole resolve, so it is installed
#    on its own.
#  * mocap/runtime_registry.py records the validated torch version per profile.
#    When the vendor torch differs from the shipped pin, this script rewrites
#    only that one value and records the change in install-receipt.json; the
#    app refuses to start a worker whose torch does not match it.
set -euo pipefail
IFS=$'\n\t'

APP_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
SELF="$APP_DIR/${BASH_SOURCE[0]##*/}"   # absolute, because the cd below breaks a relative path
cd "$APP_DIR"

DRY_RUN=false
CHECK_ONLY=false
PROFILES=shared,exmr,flow,htd
BACKEND="${RGB_MOCAP_TORCH_BACKEND:-auto}"
ASSETS=true
LOG_DIR="$APP_DIR/build/install"
RECEIPT="$APP_DIR/install-receipt.json"
# Pin list of the installer function in progress. The trap names a global, not a
# local: a trap body runs after the function frame is gone, where `$tmp` is
# unbound and `set -u` aborts the cleanup.
PIN_TMP=""
trap 'rm -rf "${PIN_TMP:-}"' EXIT

say()  { printf '\033[1m== %s\033[0m\n' "$*"; }
info() { printf '   %s\n' "$*"; }
warn() { printf 'warning: %s\n' "$*" >&2; }
die()  { printf 'error: %s\n' "$*" >&2; exit 1; }

while [ $# -gt 0 ]; do
    case "$1" in
        --help|-h)
            sed -n '2,29p' "$SELF" | sed 's/^# \{0,1\}//'
            exit 0 ;;
        --check)         CHECK_ONLY=true ;;
        --dry-run)       DRY_RUN=true ;;
        --only)          PROFILES="${2:?--only needs a comma list}"; shift ;;
        --only=*)        PROFILES="${1#*=}" ;;
        --torch-backend) BACKEND="${2:?--torch-backend needs a value}"; shift ;;
        --torch-backend=*) BACKEND="${1#*=}" ;;
        --assets)        ASSETS=true ;;
        --skip-assets)   ASSETS=false ;;
        --no-assets)     ASSETS=false ;;
        *) die "unknown option: $1 (try --help)" ;;
    esac
    shift
done

# ---------------------------------------------------------------- preflight
if ! command -v python3 >/dev/null 2>&1; then
    die "python3 is required (used for receipts and the profile-pin update)."
fi

find_uv() {
    if command -v uv >/dev/null 2>&1; then command -v uv; return; fi
    for candidate in "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv"; do
        [ -x "$candidate" ] && { printf '%s' "$candidate"; return; }
    done
    return 1
}

UV="$(find_uv || true)"

# ROCm first, then CUDA. An existing install-receipt wins, so re-running the
# installer on the same machine cannot silently switch a ROCm install to CUDA on
# a host that happens to have both an AMD and an NVIDIA card.
ROCMINFO=''
ROCM_AGENT=''
if command -v rocminfo >/dev/null 2>&1; then
    ROCMINFO="$(command -v rocminfo)"
elif [ -x /opt/rocm/bin/rocminfo ]; then
    ROCMINFO=/opt/rocm/bin/rocminfo
fi
if [ -n "$ROCMINFO" ]; then
    # The arch token itself, not the last column of the gfx line: rocminfo is
    # tab-separated, so $NF is not the agent and can be any text.
    ROCM_AGENT="$("$ROCMINFO" 2>/dev/null | grep -oE 'gfx[0-9a-z]+' | head -1 || true)"
fi

detect_backend() { # $1 = current choice, 'auto' unless --torch-backend was given
    local recorded
    [ "$1" != auto ] && { printf '%s' "$1"; return; }
    if [ -f "$RECEIPT" ]; then
        recorded="$(python3 -c "import json;print(json.load(open('$RECEIPT')).get('torch_backend',''))" 2>/dev/null || true)"
        if [ -n "$recorded" ]; then printf '%s' "$recorded"; return; fi
    fi
    if [ -n "$ROCM_AGENT" ]; then printf 'rocm'; return; fi
    if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L >/dev/null 2>&1; then
        printf 'cu128'; return
    fi
    printf 'cpu'
}
BACKEND="$(detect_backend "$BACKEND")"
case "$BACKEND" in
    rocm|cu128|cu126|cu121|cpu) ;;
    *) die "unsupported --torch-backend '$BACKEND' (rocm, cu128, cu126, cu121, cpu)" ;;
esac

free_gib() { df -Pk "$APP_DIR" | awk 'NR==2 {printf "%d", $4/1048576}'; }

run() {
    # Written with `if` rather than `false && ...` so `set -e` cannot treat the
    # no-op branch as a failure and abort the install.
    if $DRY_RUN; then
        printf '   + '
    else
        printf '   $ '
    fi
    printf '%s ' "$@"
    printf '\n'
    if $DRY_RUN; then
        return 0
    fi
    "$@"
}

# Strip the vendor-specific packages out of a pin list.
filter_requirements() { # $1 source, $2 destination
    grep -vE '^(torch|torchvision|triton|pytorch-triton)==' "$1" \
        | grep -vE '^nvidia-(cuda|cudnn|nccl|nvtx|cublas|curand|cufft|cusparse|cusolver|nvjitlink|nvrtc|cusparselt|cu13|cufile)' \
        | grep -vE '^(win32-setctime|pywin32|pywinpty|pyreadline3|wmi)==' \
        | tr -d '\r' > "$2"
}

pin_of() { grep -m1 "^$1==" "$2" | cut -d= -f3 | tr -d '\r'; }

# pin_of greps, so an absent pin arrives empty and would be installed as
# "torch==+cpu". Name the package and the requirements file instead.
need_pin() { # $1 package, $2 requirements file
    local value
    value="$(pin_of "$1" "$2")"
    [ -n "$value" ] || die "requirements pin for $1 not found in $2"
    printf '%s' "$value"
}

torch_pins() { # $1 requirements file -> "torch torchvision"
    local torch tv
    # The pins below are read with "|| exit 1": set -e is off inside the
    # $(torch_pins ...) substitution that install_torch uses.
    case "$BACKEND" in
        rocm) printf '%s %s' '2.10.0+rocm7.1' '0.25.0+rocm7.1' ;;
        cpu)  torch="$(need_pin torch "$1")" || exit 1
              tv="$(need_pin torchvision "$1")" || exit 1
              printf '%s %s' "${torch%%+*}+cpu" "${tv%%+*}+cpu" ;;
        cu*)  torch="$(need_pin torch "$1")" || exit 1
              tv="$(need_pin torchvision "$1")" || exit 1
              printf '%s %s' "${torch/+cu*/+$BACKEND}" "${tv/+cu*/+$BACKEND}" ;;
    esac
}

torch_index() {
    case "$BACKEND" in
        rocm) printf 'https://download.pytorch.org/whl/rocm7.1' ;;
        cpu)  printf 'https://download.pytorch.org/whl/cpu' ;;
        *)    printf 'https://download.pytorch.org/whl/%s' "$BACKEND" ;;
    esac
}

install_torch() { # $1 venv folder, $2 requirements file
    local pins torch tv
    pins="$(torch_pins "$2")" || exit 1; torch="${pins%% *}"; tv="${pins##* }"
    run "$UV" pip install --python "$1/bin/python" --index-url "$(torch_index)" \
        "torch==$torch" "torchvision==$tv"
}

install_base() { # $1 venv folder, $2 requirements file, $3 python series
    local venv="$1" req="$2" tmp
    [ -x "$venv/bin/python" ] || run "$UV" venv "$venv" --python "${3:-3.10}"
    tmp="$(mktemp -d)"; PIN_TMP="$tmp"
    filter_requirements "$APP_DIR/$req" "$tmp/pins.txt"
    grep -vE '^chumpy==' "$tmp/pins.txt" > "$tmp/normal.txt" || true
    run "$UV" pip install --python "$venv/bin/python" --no-deps pip setuptools wheel
    run "$UV" pip install --python "$venv/bin/python" --no-deps -r "$tmp/normal.txt"
    if grep -qE '^chumpy==' "$tmp/pins.txt"; then
        run "$UV" pip install --python "$venv/bin/python" --no-deps \
            --no-build-isolation "chumpy==$(pin_of chumpy "$tmp/pins.txt")"
    fi
    install_torch "$venv" "$APP_DIR/$req"
    rm -rf "$tmp"
}

install_overlay() { # $1 overlay folder, $2 requirements file, $3 base venv
    local tmp
    tmp="$(mktemp -d)"; PIN_TMP="$tmp"
    filter_requirements "$APP_DIR/$2" "$tmp/pins.txt"
    mkdir -p "$1"
    run "$UV" pip install --python "$3/bin/python" --target "$1" --no-deps -r "$tmp/pins.txt"
    rm -rf "$tmp"
}

# -------------------------------------------------------------- verification
verify_profile() { # $1 profile key, $2 interpreter, $3 extra python lines
    if $DRY_RUN; then
        printf '   + verify %s\n' "$1"
        return 0
    fi
    "$2" -I -c "
import sys
sys.path.insert(0, '.')
from mocap.runtime_registry import activate
report = activate('.', '$1')
$3
print('   verified %s: torch %s' % ('$1', report['packages']['torch']))
"
}

have() { printf '%s' "$1" | tr ',' '\n' | sed 's/^ *//; s/ *$//' | grep -qx "$2"; }

# Pin the vendor torch version into mocap/runtime_registry.py so activate()
# accepts what was actually installed. Only the 'torch':'...' value inside the
# affected PROFILES lines changes; the file is otherwise untouched.
update_profile_pins() { # $@ = profile=torch pairs
    if $DRY_RUN; then
        local pair
        for pair in "$@"; do
            info "(dry run) would pin ${pair%%=*} torch ${pair#*=} in mocap/runtime_registry.py"
        done
        return 0
    fi
    python3 - "$@" <<'PY'
import re, sys
path = 'mocap/runtime_registry.py'
text = open(path, encoding='utf-8', newline='').read()
changed = []
for pair in sys.argv[1:]:
    key, torch_version = pair.split('=', 1)
    def swap(match):
        if match.group(2) != torch_version:
            changed.append(key)
        return match.group(1) + torch_version + match.group(3)
    # Anchored to this profile's own packages={...} dict, so a reordered dict or
    # a second 'torch' key elsewhere on the line cannot be rewritten by mistake.
    pattern = re.compile(r"(^\s*'" + re.escape(key) + r"': dict\(.*?packages=\{[^}]*?'torch':')([^']*)(')", re.M)
    text = pattern.sub(swap, text)
open(path, 'w', encoding='utf-8', newline='').write(text)
for pair in sys.argv[1:]:
    print('   profile torch pin:', pair.replace('=', ' -> '))
if not changed:
    print('   (all pins already current)')
PY
}

# The pinned source assets (joint regressors, mean-shape NPZ, ...) live in the
# upstream repositories next to their code and are not model weights. They are
# listed in installer/external-assets.json with a SHA-256 each.
fetch_external_assets() {
    $DRY_RUN && { info "(dry run) would verify/fetch installer/external-assets.json"; return 0; }
    python3 - <<'PY'
import hashlib, json, sys, urllib.request
from pathlib import Path
spec = json.loads(Path('installer/external-assets.json').read_text(encoding='utf-8'))
failed = 0
for item in spec['files']:
    target, want = Path(item['path']), item['sha256']
    if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == want:
        print('   ok    ', target)
        continue
    target.parent.mkdir(parents=True, exist_ok=True)
    for url in item['urls']:
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                data = response.read()
        except Exception as error:
            print('   retry ', url.rsplit('/', 1)[-1], type(error).__name__, file=sys.stderr)
            continue
        if hashlib.sha256(data).hexdigest() != want:
            print('   hash  ', url, file=sys.stderr)
            continue
        target.write_bytes(data)
        print('   got   ', target)
        break
    else:
        failed += 1
        print('   FAILED', item['path'], file=sys.stderr)
if failed:
    sys.exit('external assets missing: %d (see MODELS.md)' % failed)
print('   %d source asset(s) verified' % len(spec['files']))
PY
}

# ------------------------------------------------------------------- --check
report_state() {
    say "RGB MoCap $(cat VERSION 2>/dev/null || echo '(unknown version)') - install check"
    info "folder     : $APP_DIR"
    info "system     : $(uname -srm)"
    info "torch set  : $BACKEND ($(torch_index))"
    info "uv         : ${UV:-MISSING - install from https://docs.astral.sh/uv/}"
    info "free disk  : $(free_gib) GiB"
    if [ -n "$ROCM_AGENT" ]; then
        info "gpu        : $ROCM_AGENT (ROCm $(cat /opt/rocm/.info/version 2>/dev/null || hipconfig --version 2>/dev/null | head -1 || echo 'installed'))"
    elif command -v nvidia-smi >/dev/null 2>&1; then
        info "gpu        : $(nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader 2>/dev/null | head -1)"
    else
        info "gpu        : none detected - the CPU path works but reconstruction is slow"
    fi
    if [ -f "$RECEIPT" ]; then
        info "installed  : $(python3 -c "import json;r=json.load(open('$RECEIPT'));t=r.get('torch');print(r.get('torch_backend'),' '.join('%s=%s' % kv for kv in t.items()) if isinstance(t,dict) else 'torch pins: %r' % (t,),r.get('built_at'))" 2>/dev/null || echo 'receipt unreadable')"
    fi
    for key in shared exmr flow htd; do
        local folder=python
        case "$key" in
            shared) folder=runtime ;;
            exmr)   folder=runtime_exmr ;;
            flow)   folder=runtime_flow ;;
            htd)    folder=runtime_htd ;;
        esac
        if [ "$key" = shared ] || [ "$key" = exmr ]; then
            if [ -x "$folder/bin/python" ]; then
                info "$key runtime: present ($folder)"
            else
                info "$key runtime: MISSING ($folder) - ./install.sh --only $key"
            fi
        elif [ -d "$folder" ]; then
            info "$key runtime: present (overlay $folder)"
        else
            info "$key runtime: MISSING (overlay $folder) - ./install.sh --only $key"
        fi
    done
    if [ -f installer/external-assets.json ] && ! $DRY_RUN; then
        # Presence alone is not enough: fetch_external_assets re-downloads a file
        # whose SHA-256 does not match, so --check has to hash them too or it can
        # report "all present" while a real run would still refetch.
        asset_notes="$(python3 - <<'PY' 2>/dev/null
import hashlib, json
from pathlib import Path
spec = json.loads(Path('installer/external-assets.json').read_text(encoding='utf-8'))
files = spec['files']
present = [f for f in files if Path(f['path']).is_file()]
missing = len(files) - len(present)
changed = sum(hashlib.sha256(Path(f['path']).read_bytes()).hexdigest() != f['sha256']
              for f in present)
notes = []
if missing:
    notes.append('%d missing' % missing)
if changed:
    notes.append('%d hash mismatch' % changed)
print(', '.join(notes) + ' - ./install.sh --assets' if notes else 'all present and hash-verified')
PY
)" || true
        info "source assets: ${asset_notes:-cannot read installer/external-assets.json}"
    fi
    if [ -d models ]; then
        info "weights    : $(find -L models -type f \( -name '*.pt' -o -name '*.pth' -o -name '*.ckpt' -o -name '*.safetensors' -o -name '*.npz' -o -name '*.pkl' \) | wc -l) file(s) under models/ - see MODELS.md"
    else
        info "weights    : models/ is missing; create it so weights stay off the RAM work root"
    fi
    if [ -x runtime/bin/python ] && ! $DRY_RUN; then
        runtime/bin/python -I -c "
import sys
sys.path.insert(0, '.')
from mocap.models import missing, STAGE_REQUIREMENTS
ready = [s for s in STAGE_REQUIREMENTS if not missing(s)]
print('   model sets : %d of %d stages have their files (Model Manager shows the rest)' % (len(ready), len(STAGE_REQUIREMENTS)))
" 2>/dev/null || warn "could not read the model registry"
    fi
}

if $CHECK_ONLY; then
    report_state
    exit 0
fi

# --------------------------------------------------------------------- build
say "RGB MoCap installer"
info "version $BACKEND torch, profiles: $PROFILES"
if ! $DRY_RUN; then
    have "$PROFILES" shared || warn "flow/htd need the shared runtime; they will only verify if it is installed"
    if have "$PROFILES" flow || have "$PROFILES" htd || have "$PROFILES" exmr; then
        [ -n "$UV" ] || die "uv is required to build runtimes: https://docs.astral.sh/uv/getting-started/installation/"
        mkdir -p "$LOG_DIR"
    fi
    info "logs: $LOG_DIR"
fi

if have "$PROFILES" shared; then
    say "shared runtime (GUI, tracking, export)"
    install_base runtime requirements/runtime-shared.txt 3.10
fi
if have "$PROFILES" exmr; then
    say "ExMR runtime (Python 3.12, separate from the shared base)"
    install_base runtime_exmr requirements/runtime-exmr.txt 3.12
fi
if have "$PROFILES" flow; then
    say "FlowHMR overlay (added to the shared runtime)"
    [ -e runtime/bin/python ] || $DRY_RUN || die "build the shared runtime first: ./install.sh --only shared"
    install_overlay runtime_flow requirements/runtime-flow.txt runtime
fi
if have "$PROFILES" htd; then
    say "HTD overlay (temporal refinement)"
    [ -e runtime/bin/python ] || $DRY_RUN || die "build the shared runtime first: ./install.sh --only shared"
    install_overlay runtime_htd requirements/runtime-htd.txt runtime
fi

if $ASSETS; then
    say "third-party source assets (not model weights)"
    fetch_external_assets
fi

say "pin the installed torch version into the runtime registry"
# flow and htd overlay the shared runtime, so they carry its torch; ExMR has its
# own base and its own pin in requirements/runtime-exmr.txt.
PIN_PAIRS=()
if have "$PROFILES" shared || have "$PROFILES" flow || have "$PROFILES" htd; then
    shared_pins="$(torch_pins "$APP_DIR/requirements/runtime-shared.txt")"
    for key in shared flow htd; do
        if have "$PROFILES" "$key"; then
            PIN_PAIRS+=("$key=${shared_pins%% *}")
        fi
    done
fi
if have "$PROFILES" exmr; then
    exmr_pins="$(torch_pins "$APP_DIR/requirements/runtime-exmr.txt")"
    PIN_PAIRS+=("exmr=${exmr_pins%% *}")
fi
# Absent on an incomplete release tree; without the guard python3 dies with a
# raw FileNotFoundError traceback instead of the installer's error line.
[ -f mocap/runtime_registry.py ] || die "mocap/runtime_registry.py is missing; the release tree is incomplete"
update_profile_pins "${PIN_PAIRS[@]}"

say "verify"
$DRY_RUN || mkdir -p models
if have "$PROFILES" shared && [ -x runtime/bin/python ]; then
    verify_profile shared runtime/bin/python "import PySide6, cv2, torch, gdown, psutil, requests" \
        || die "the shared runtime did not verify (traceback above). Delete runtime/ and re-run ./install.sh --only shared."
fi
if have "$PROFILES" exmr && [ -x runtime_exmr/bin/python ]; then
    verify_profile exmr runtime_exmr/bin/python "import torch, cv2, numpy" \
        || die "the ExMR runtime did not verify (traceback above). Delete runtime_exmr/ and re-run ./install.sh --only exmr."
fi
if have "$PROFILES" flow && [ -x runtime/bin/python ]; then
    verify_profile flow runtime/bin/python "import torchdiffeq, pytorch_lightning, omegaconf, transforms3d" \
        || die "the FlowHMR overlay did not verify (traceback above). Delete runtime_flow/ and re-run ./install.sh --only flow."
fi
if have "$PROFILES" htd && [ -x runtime/bin/python ]; then
    verify_profile htd runtime/bin/python "import timm" \
        || die "the HTD overlay did not verify (traceback above). Delete runtime_htd/ and re-run ./install.sh --only htd."
fi

if ! $DRY_RUN; then
    python3 - "$RECEIPT" "$BACKEND" "${PROFILES}" "${UV:-unknown}" "${PIN_PAIRS[@]}" <<'PY'
import datetime, json, os, sys
receipt, backend, profiles, uv, pairs = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5:]
json.dump({
    'product': 'RGB MoCap',
    'version': open('VERSION', encoding='utf-8').read().strip() if os.path.exists('VERSION') else '',
    'built_at': datetime.datetime.now().astimezone().isoformat(timespec='seconds'),
    'torch_backend': backend,
    'torch': dict(pair.split('=', 1) for pair in pairs),
    'profiles': [p for p in profiles.split(',') if p],
    'uv': uv,
    'model_weights_included': False,
}, open(receipt, 'w', encoding='utf-8'), indent=2)
print('   receipt:', receipt)
PY
    say "done"
    info "next: ./install.sh --check   then   ./rgbomap"
    info "weights: MODELS.md lists every file; the app's Model Manager fetches or imports them."
fi
