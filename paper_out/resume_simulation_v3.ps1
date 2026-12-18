# Starts or resumes the design-v3 run (chosen penalty moves + real Mindbreaker). Safe to run again after a
# shutdown: it continues from the saved games. Progress: paper_out\sim2\results\logs\v3.log
$busy = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'sim\.(supervise|runner)' }
if ($busy) { "Already running (PID $($busy[0].ProcessId)); nothing started."; exit }
$r   = 'C:\pentaprotocol\paper_out\sim2'
$py  = 'C:\pentaprotocol\.claude\worktrees\funny-shamir-91580d\research\.venv\Scripts\python.exe'
$cmd = "cmd /c `"set PYTHONDONTWRITEBYTECODE=1&& cd /d $r && $py -m sim.supervise results\raw\run_v3 --workers 12 >> results\logs\v3.log 2>&1 && $py check_v3.py results\raw\run_v3 >> results\logs\v3_check.log 2>&1`""
$si  = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ShowWindow = [uint16]0}
$res = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine = $cmd; ProcessStartupInformation = $si}
"ReturnValue=$($res.ReturnValue) ProcessId=$($res.ProcessId)  (0 = started)"
