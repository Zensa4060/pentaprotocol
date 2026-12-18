# Resumes the PentaProtocol first-player simulation where it stopped (paused 2026-12-22 ~09:10 IST).
# Same chain as the 21 Dec launch: supervise (resumes from the CSVs) -> analyze --ksens -> paper_tables -> report.
# Runs detached with no window; progress: research\results\logs\full_run_v2.log
$r   = 'C:\pentaprotocol\.claude\worktrees\funny-shamir-91580d\research'
$py  = '.venv\Scripts\python.exe'
$run = 'results\raw\run_20261218T164713'
$fin = '>> results\logs\finish.log 2>&1'
$cmd = "cmd /c `"cd /d $r && $py -m sim.supervise $run --workers 12 >> results\logs\full_run_v2.log 2>&1 && $py -m sim.analyze $run --ksens results\raw\run_20261219T131108_ksens_k2 $fin && $py -m sim.paper_tables results\summary paper $fin && $py -m sim.report $run $fin`""
$si  = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ShowWindow = [uint16]0}
$res = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine = $cmd; ProcessStartupInformation = $si}
"ReturnValue=$($res.ReturnValue) ProcessId=$($res.ProcessId)  (0 = started)"
