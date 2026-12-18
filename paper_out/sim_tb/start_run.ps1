# Starts or continues the 6x6 Timebreaker run. Progress: paper_out\sim_tb\results\logs\tb.log
$busy = Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'python' -and $_.CommandLine -match 'run_all\.py|sim\.runner' }
if ($busy) { "Already running (PID $($busy[0].ProcessId)); nothing started."; exit }
$py  = 'C:\pentaprotocol\.claude\worktrees\funny-shamir-91580d\research\.venv\Scripts\python.exe'
$cmd = "cmd /c `"set PYTHONDONTWRITEBYTECODE=1&& cd /d C:\pentaprotocol\paper_out\sim_tb && $py run_all.py >> results\logs\tb.log 2>&1`""
$si  = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ShowWindow = [uint16]0}
$res = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine = $cmd; ProcessStartupInformation = $si}
"ReturnValue=$($res.ReturnValue) ProcessId=$($res.ProcessId)  (0 = started)"
