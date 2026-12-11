#!/usr/bin/env bash
# Build NAS NPB 3.4.3 OpenMP CG (classes A and B) from the official NASA tarball and install it where
# the shared runner's npb-cg adapter expects it: /opt/gangsched/workloads/npb/cg.{A,B}.x.
# Same version, compiler and flags as the original build (experiments/2026-11-12_EXPLORE_real-workloads,
# omp-build: gfortran, FFLAGS = -O3 -fopenmp). Idempotent: an existing binary is kept.
# Run in guest as root:  make -C src/env workloads   (= bash run.sh setup-npb)
set -euo pipefail
W=/opt/gangsched/workloads; B=/opt/gangsched/build/npb
URL=https://www.nas.nasa.gov/assets/nas/npb/NPB3.4.3.tar.gz
SHA=a97c03d7e87ab826fba79c754415a13632c5273877abad270c85201db0f86aeb   # tarball used for the original build
mkdir -p "$W/npb" "$B"
command -v gfortran >/dev/null || { echo "== apt install gfortran"; DEBIAN_FRONTEND=noninteractive apt-get install -y -q gfortran < /dev/null | tail -3; }
echo "== $(gfortran --version | sed -n 1p)"
cd "$B"
if [[ ! -d NPB3.4.3 ]]; then
  [[ -f NPB3.4.3.tar.gz ]] || curl -fL -s -S -o NPB3.4.3.tar.gz "$URL" < /dev/null
  echo "$SHA  NPB3.4.3.tar.gz" | sha256sum -c -
  tar xzf NPB3.4.3.tar.gz
fi
O=$B/NPB3.4.3/NPB3.4-OMP
cp "$O/config/make.def.template" "$O/config/make.def"
sed -i -E 's/^FFLAGS\s*=.*/FFLAGS = -O3 -fopenmp/; s/^FLINKFLAGS\s*=.*/FLINKFLAGS = $(FFLAGS)/' "$O/config/make.def"
grep -E '^(FC|FFLAGS|FLINKFLAGS)\s*=' "$O/config/make.def"
for c in A B; do
  if [[ -x $W/npb/cg.$c.x ]]; then echo "cg.$c.x: present, kept"; continue; fi
  echo "cg.$c.x: building"
  make -C "$O" cg CLASS=$c > "$B/build-cg-$c.log" 2>&1 < /dev/null || { tail -20 "$B/build-cg-$c.log"; exit 1; }
  install -m 755 "$O/bin/cg.$c.x" "$W/npb/cg.$c.x"
done
cp "$O/config/make.def" "$W/npb/make.def"
echo "== check: cg.A.x, 4 threads on CPUs 1-4"
OMP_NUM_THREADS=4 OMP_WAIT_POLICY=passive timeout 120 taskset -c 1-4 "$W/npb/cg.A.x" < /dev/null | grep -E 'Time in seconds|Verification'
OMP_NUM_THREADS=4 OMP_WAIT_POLICY=passive timeout 120 taskset -c 1-4 "$W/npb/cg.A.x" < /dev/null | grep -q 'Verification    =               SUCCESSFUL'
echo "== SHA256SUMS (every workload file present)"
( cd "$W" && find . -type f \( -name llama-bench -o -name '*.so*' -o -name '*.gguf' -o -name 'cg.*.x' \) | sort | xargs sha256sum ) > "$W/SHA256SUMS"
cat "$W/SHA256SUMS"
echo "OK: NPB CG installed in $W/npb"
