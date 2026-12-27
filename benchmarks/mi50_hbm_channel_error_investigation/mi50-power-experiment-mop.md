# Method of procedure: MI50 temporary power-limit experiment

**Status: preflight ready; power-table modification is not yet ready to execute.** Prepared 2026-12-27 from the project's recovery notes, the measured card state and the sources below. This procedure does not promise that the GPU cannot latch or hang. A PowerPlay table write reinitializes GPU power management; even restoration requires another such write. The card has a documented history of a latch requiring a physical cold AC drain.

## Decision

Keep the current firmware and first investigate whether an offline 200 W candidate for this precise live table can be independently decoded and checked. Do not flash a VBIOS for this experiment. Only move to a live edit if the candidate and the restore operation have been reviewed for the running driver, and you are physically present to monitor cooling and perform recovery. The nominal 200 W is a proposed first step, not a verified safe maximum or a guaranteed effective limit. Do not change voltage, clocks, thermal limits or fan settings as part of that candidate.

The strongest [published report for the exact `113-D1640600-104` ROM](https://github.com/srvr-farm/mi50-gaming) says that its author used another signed Pro VII VBIOS followed by runtime PowerPlay injection; it does **not** establish that the same runtime-only change succeeds on our present ROM. Another [MI50 report](https://forum.level1techs.com/t/mi25-stable-diffusions-100-hidden-beast/194172?page=15) used a Radeon VII PowerPlay table, but lacks the details necessary to establish that it matches this machine. Neither validates a 200 W patch for our exact setup. The [Linux driver documentation](https://www.kernel.org/doc/html/latest/gpu/amdgpu/thermal.html) says a `pp_table` write attempts to upload a new table and reinitialize PowerPlay. [UPP](https://github.com/sibradzic/upp) supports Vega and Radeon VII table editing, but support for a table format does not establish that a specific patch will be accepted safely.

## Current observations

- The card reported VBIOS `113-D1640600-104`, 16 GB and a 190 W reported maximum. The live 1,730-byte table matched the repository reference byte for byte during the last check.
- The 8-second repository boost check reached 1700 MHz, 143 W, 62 °C junction and 11.65 TFLOP/s FP32. This short workload did not reach the 190 W ceiling, so it cannot measure the benefit of raising it. The latest larger GEMM and stereo results are recorded in the repository.
- The last read-only check found no ROCm KFD processes, all four sleep/suspend targets masked, and `coolercontrold.service` enabled. These can change; check again immediately before a run. An enabled service does not prove the actual fan is spinning or controlled by GPU junction temperature.
- The repository's `restore-boost.sh` saves and re-uploads the **current** table. If the current table is already modified, it does not restore the original. Preserve a separate baseline before any write.

## Phase 1: read-only preflight

1. Be at the machine with access to the PSU switch and AC cord. Finish and save all GPU work. Ensure adequate cooling and power delivery, check that the external fan is operating, and understand how it is controlled. Do not run this unattended. Avoid suspend and GPU resets.
2. In a normal host terminal, run the following. The last command checks kernel compute processes but does not prove all graphics users are idle.

   ```bash
   cd [local-path]
   rocm-smi --showvbios --showmaxpower --showpower --showtemp --showperflevel --showpids
   systemctl is-enabled sleep.target suspend.target hibernate.target hybrid-sleep.target
   systemctl is-active coolercontrold.service
   ./gpu-boost/tools/verify-boost.sh 8 20000
   ```

3. Confirm the MI50 is the device tested: `verify-boost.sh` prints its OpenCL device and GPU telemetry. The test should say `RESULT: PASS` and reach at least 1500 MHz under load. An idle reading of 859/860 MHz is normal and cannot diagnose a latch. If the workload fails, hangs, reports a different device, or boost fails, stop; use the project's `BOOST_RECOVERY.md` instead of proceeding. Do not forcibly kill a hung GPU job or trigger a GPU reset as a routine response.
4. Inspect junction and memory temperature, power and clocks while a representative workload runs. Identify the actual GPU cooling method and verify its response. Write down ambient temperature, fan configuration, workload and duration. A quick 8-second check is not a thermal stability test. If the junction reaches **85 °C during the proposed experiment**, end the workload normally and reassess cooling; this conservative stop point is an experiment choice, not an AMD specification or a guarantee of safety. Stop earlier for unexpected fan behavior, rapidly rising temperature, driver errors or other abnormalities. If a job cannot end normally, follow the recovery notes rather than repeatedly issuing reset commands.
5. Inspect the stock driver and recovery safeguards described in `BOOST_RECOVERY.md`. The notes call for a stock driver and warn against the old hard-DPM patch. Confirm no scheduled tuning service will rewrite the table or force clocks. Check the output of `systemctl list-unit-files 'mi50*' --no-pager`; examine any enabled unit. Do not enable the old hard-DPM timer or switch the performance level to `high` for this experiment.

## Phase 2: capture an independent backup

From the same host terminal, with no GPU jobs running, save the live table into a private directory. This only reads sysfs; it does not change the GPU. The common helper identifies the card by device ID; verify there is only one matching card and that it is the intended MI50.

```bash
cd [local-path]
source gpu-boost/tools/mi50-common.sh
mi50_detect || { echo 'MI50 not found'; return 1 2>/dev/null || exit 1; }
printf 'Detected %s\n' "$MI50_CARD_DEV"
umask 077
MI50_BACKUP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/mi50-pp-backup.XXXXXXXX")"
python3 - "$MI50_CARD_DEV/pp_table" "$MI50_BACKUP_DIR/original.bin" <<'PY'
from pathlib import Path
import hashlib, sys
live, destination = map(Path, sys.argv[1:])
data = live.read_bytes()
if len(data) != 1730:
    raise SystemExit(f'Unexpected table size {len(data)}; stop and investigate')
destination.write_bytes(data)
print('Backup:', destination)
print('SHA-256:', hashlib.sha256(data).hexdigest())
PY
python3 gpu-boost/tools/parse_pptable.py "$MI50_BACKUP_DIR/original.bin" | head -45
```

Record the printed backup location and hash. Save an additional copy to a private persistent location if the experiment may span a reboot; `/tmp` may be cleared at reboot. Do not overwrite the backup. Re-read the live table and compare it byte for byte with the backup immediately before any future write. If the table, card selection, VBIOS, driver, or power state differs from preflight, stop and repeat the review.

## Phase 3: offline candidate and review — stop point

Prepare the candidate as a separate file from the backup, without touching sysfs. Independently decode both files against the actual installed Vega20 driver structures and compare every byte. The live table read on this machine showed three 190 W header limits plus AC and DC socket limits, but **that observation alone does not prove which fields should be edited together**, whether the SMU will accept them, or whether a reported change will alter actual behavior. Establish those facts before preparing any write command. Confirm no clocks, voltages, thermal limits, feature masks, current limits or unrelated bytes have changed. Verify the target and baseline files, device identification, checksum, and full single-write/rollback logic before proceeding.

At this stage there is deliberately **no power-table write command**: the exact 200 W field selection and behavior on `113-D1640600-104` have not been validated. A successful file edit, an accepted sysfs write, or a higher number displayed by `rocm-smi` alone would not prove that the physical cap has changed.

## Phase 4: only after a candidate and restore operation are validated

With a physical operator present, the computer idle, the original file backed up and cooling confirmed, apply one reviewed runtime change only. Do not combine it with a VBIOS flash, boot parameter, driver change, overclock, undervolt, fan rewrite, or persistent startup service. Keep a separate terminal for telemetry and kernel messages. Check the write result, active table and power cap; stop if the change is rejected or unexpected. Avoid using unreviewed commands from another card's profile.

If the cap appears to change, run a short check with normal termination, then compare the same sustained, power-limited workload at baseline and candidate settings while recording clocks, power, junction/HBM temperature, errors, duration and throughput. Repeat the original LAS2-S stereo inference at the same resolution and precision: a higher power cap might help GEMM but not necessarily stereo inference. Compare identical inputs and outputs for numerical differences. The existing 8-second boost check is a health check, not a benchmark proving 200 W performance. A short pass does not establish training stability.

After testing, use the **separately reviewed** restore operation to upload the exact saved original table. Because that upload also reinitializes power management, verify its result, compare the readback byte for byte, confirm the reported cap and run the boost check again. Do not assume a higher cap, changed table, or subsequent recovery merely from a successful command exit status. Preserve the logs and identify any GPU reset or SMU errors. No persistent service should load the experimental table.

## Recovery and contingencies

If normal boost fails, open `BOOST_RECOVERY.md` in the project. Its ordered recovery is: verify the stock driver; if the SMU is latched, fully shut down, switch the PSU off and unplug AC, hold the case power button for 10 seconds, wait at least five minutes, reconnect and boot; then use the repository's own-table re-upload and boost verification as documented. A table upload may re-arm DPM but cannot be assumed to clear the firmware latch. A reboot may discard a temporary table while the separate SMU latch persists. Do not assume a reboot alone clears the latch.

If the system becomes unresponsive, follow the physical recovery process in `BOOST_RECOVERY.md`; do not issue repeated GPU reset or DPM pinning commands. If the re-upload or recovery fails, stop and investigate with the logs. The repository also describes the risks of MODE1/MODE2 resets and the old hard-DPM patch.

## Root access choices

The agent session previously had `no_new_privs` set, so `sudo` could not elevate even after requesting broader filesystem access. Do not send a password in chat. A new tool session would need genuine host root access and writable access to the intended GPU sysfs node, provided by the application or its administrator; a normal sandbox escalation did not grant this. No specific desktop setting for enabling that access has been verified.

The more controlled alternative is for the operator to run a narrowly scoped, separately reviewed apply/restore helper from a normal host terminal using `sudo`, after checking its exact contents and the candidate. Keep privileged operations limited to the single target GPU and table; do not change sysfs permissions globally or install a broad passwordless sudo rule. A sudo prompt proves authorization, not that a candidate is technically safe.
