@echo off
chcp 936 >nul 2>nul
title 一键删除 pattern-codegen
rem =============================================================
rem  一键删除「题目→代码」工具 pattern-codegen（先解锁，再删目录）
rem
rem  为什么需要它：后端 python.exe 和浮窗 pythonw.exe 在跑的时候，
rem  python 本体、torch 那一堆 DLL、ai\model 的权重文件全被系统锁住；
rem  启动.bat 留下的黑窗口还把整个文件夹当成自己的当前目录。
rem  直接删必然报「正在被另一个程序使用」或干脆删不掉。
rem  本脚本按「进程的可执行文件或命令行落在这个目录里」精确找人，
rem  只结束本工具自己的进程，不碰机器上其它 Python。
rem
rem  用法：把本文件放进解压出来的 pattern-codegen 目录里，双击它。
rem        不想看确认弹窗：  一键删除.bat /y
rem        它只删自己所在的那个目录，不接路径参数（防误删）。
rem
rem  改这个文件请改母本 G:\讨论\一键删除.src.bat（UTF-8），
rem  再用 G:\讨论\pcg_build.py 生成这份 GBK+CRLF 的可执行版（回归测试 G:\讨论\pcg_e2e.py）。
rem  便携包里 .bat 也一律是 GBK+CRLF，cmd 才认中文。
rem  chcp 排在最前：这台机器的控制台代码页可能不是 936，不切的话中文会花屏。
rem  文件里夹着多字节中文时中途换代码页会让后面的行解析错位。
rem =============================================================

rem ------------------------------------------------------------
rem 参数
rem ------------------------------------------------------------
set "YESFLAG="
:args
if "%~1"=="" goto args_done
if /i "%~1"=="/y"     set "YESFLAG=1" & shift & goto args
if /i "%~1"=="/yes"   set "YESFLAG=1" & shift & goto args
if /i "%~1"=="__GO__" set "RELOC=1"   & shift & goto args
shift
goto args
:args_done

rem ------------------------------------------------------------
rem 第一趟：给自己找个临时落脚处，复制到那儿再跑第二趟。
rem 双击时 cmd 的当前目录就是这个文件夹，而且它一直攥着本文件的句柄，
rem 不换地方就删不掉自己所在的目录。临时目录名必须带随机后缀：
rem 用固定名的话，上一次没退干净的副本会占着那个文件，copy 直接失败。
rem ------------------------------------------------------------
if defined RELOC goto body
set "STAMP=%TIME: =0%"
set "STAMP=%STAMP::=%"
set "PCGSRC=%~f0"
set "TRYBASE=1"

:pick_work
if %TRYBASE% GTR 3 goto work_none
set "BASE="
if %TRYBASE%==1 set "BASE=%TEMP%"
if %TRYBASE%==2 set "BASE=%LOCALAPPDATA%\Temp"
if %TRYBASE%==3 set "BASE=%SystemRoot%\Temp"
if not defined BASE (set /a TRYBASE+=1 & goto pick_work)
set "WORK=%BASE%\pcg_uninst_%STAMP%_%RANDOM%"
if exist "%WORK%" (set /a TRYBASE+=1 & goto pick_work)
mkdir "%WORK%" 2>nul
if errorlevel 1 (set /a TRYBASE+=1 & goto pick_work)
rem 先让 PowerShell 复制自己：cmd 正攥着这个 .bat，copy 有时会失败，
rem PowerShell 按 ReadWrite 共享打开文件，基本都能成。路径走环境变量，省得转义引号。
set "DST=%WORK%\pcg_uninst.bat"
set "PCGCMD=Copy-Item -LiteralPath $env:PCGSRC -Destination $env:DST -Force"
powershell -NoProfile -ExecutionPolicy Bypass -Command "%PCGCMD%" >nul 2>nul
if not exist "%DST%" copy /y "%PCGSRC%" "%DST%" >nul
if not exist "%DST%" (set /a TRYBASE+=1 & goto pick_work)
goto work_ok

:work_none
echo 【提示】临时目录一个都写不进去，改成原地处理。
echo         占用照样结束、文件照样删空，只是最后会剩这一个 bat 本身
echo         （它正在被运行，Windows 不让自己删自己），你手动删掉就干净了。
set "PCGINPLACE=1"

:work_ok
set "PCGDIR=%~dp0"
set "PCGYES=%YESFLAG%"
if defined WORK set "PCGWORK=%WORK%"
if defined PCGINPLACE goto body
start "" "%WORK%\pcg_uninst.bat" __GO__
exit /b

rem ------------------------------------------------------------
rem 第二趟：真正干活
rem ------------------------------------------------------------
:body
ping -n 2 127.0.0.1 >nul
cd /d "%TEMP%"
if not defined PCGDIR set "PCGDIR=%~dp0"
if defined PCGYES set "YESFLAG=1"

rem 要盯的进程类型。cmd.exe 也在内（启动.bat 那个黑窗口会把目录当成当前目录钉住）。
rem 筛选条件里按 PID 排除整条祖先链（自己那个 cmd、以及启动自己的终端），不会误杀用户窗口。
set "PCGNAMES=python.exe,pythonw.exe,cmd.exe"

set "RAW=%PCGDIR%"
if "%RAW:~-1%"=="\" set "RAW=%RAW:~0,-1%"
for %%A in ("%RAW%") do set "TARGET=%%~fA"
set "PCGDIRX=%TARGET%"
set "PCGPAT=%TARGET%\*"
set "PCGARG=*%TARGET%*"

echo(
echo  目标目录： %TARGET%

rem ------------------------------------------------------------
rem 安全闸：目录不存在、是盘符根、没有 server.py 的一律不碰
rem ------------------------------------------------------------
if not exist "%TARGET%\" (
    echo 【已取消】目录不存在，没什么可删的。
    goto finish
)
if "%TARGET:~3%"=="" (
    echo 【已取消】目标是盘符根目录，太危险，不做。
    goto finish
)
if not exist "%TARGET%\server.py" (
    echo 【已取消】这个目录里没有 server.py，看着不像本工具。
    echo 要删的就是它的话请自己手动删，本脚本只敢删自己的目录。
    goto finish
)

rem PowerShell 探活：这台机器用不了就走纯批处理的兜底路线
set "PSBAD="
powershell -NoProfile -Command "Write-Host pcgok" 2>nul | findstr /c:"pcgok" >nul || set "PSBAD=1"
if defined PSBAD (
    echo(
    echo 【注意】这台机器的 PowerShell 跑不起来，脚本只能按端口结束 9431 上的后端，
    echo         浮窗进程要你自己结束，否则文件删不干净。
    goto confirm
)

rem 占用清单。注意：这段不能写进 if 的括号块里，否则 %PS1% 会在解析期展开成空。
rem $pp = 启动这个 PowerShell 的那个 cmd 的 PID，也就是脚本自己的窗口，绝不能杀它。
set "PS1=$d=$env:PCGPAT; $a=$env:PCGARG; $n=$env:PCGNAMES -split ',';"
set "PS1=%PS1% $g=@(); if(Get-Command Get-CimInstance -EA SilentlyContinue){$g=@(Get-CimInstance Win32_Process)}elseif(Get-Command Get-WmiObject -EA SilentlyContinue){$g=@(Get-WmiObject Win32_Process)};"
set "PS1=%PS1% $anc=@($PID); for($h=0;$h -lt 8;$h++){ $cur=$anc[($anc.Count-1)]; $nx=0; foreach($x in $g){ if($x.ProcessId -eq $cur){$nx=$x.ParentProcessId} }; if($nx -eq 0){break}; $anc+=$nx };"
set "PS1=%PS1% $m=@(); foreach($p in $g){ if(($n -contains $p.Name) -and (($p.ExecutablePath -like $d) -or ($p.CommandLine -like $a)) -and ($anc -notcontains $p.ProcessId)){$m+=$p} };"
set "PS1=%PS1% $f=@(Get-ChildItem -LiteralPath $env:PCGDIRX -Recurse -Force -EA SilentlyContinue | Where-Object { -not $_.PSIsContainer });"
set "PS1=%PS1% $s2=0; foreach($x in $f){$s2=$s2+$x.Length};"
set "PS1=%PS1% Write-Host ('目录内容： ' + $f.Count + ' 个文件，约 ' + ('{0:N0}' -f ($s2/1048576)) + ' MB');"
set "PS1=%PS1% Write-Host ('占用它的进程： ' + $m.Count + ' 个');"
set "PS1=%PS1% foreach($p in $m){ $c=$p.CommandLine; if($c){ if($c.Length -gt 140){$c=$c.Substring(0,140)+'...'} } else {$c='(读不到命令行)'}; Write-Host ('   PID ' + $p.ProcessId + '  ' + $p.Name + '  ' + $c) };"
set "PS1=%PS1% if($m.Count -eq 0){Write-Host '   没有本工具进程在跑。'}"
call :ps "%PS1%"

rem ------------------------------------------------------------
rem 二次确认
rem ------------------------------------------------------------
:confirm
if defined YESFLAG goto kill
echo(
set "ANS="
set /p "ANS=确认删除以上目录？【不可恢复】输入 Y 回车继续，输入其它内容即取消："
if /i not "%ANS%"=="Y" (
    echo 已取消，什么都没动。
    goto finish
)

:kill
rem 先让后端自己退出（正在生成时它会拒绝，那就硬来）
where curl.exe >nul 2>nul && (curl.exe -s -m 3 -X POST http://127.0.0.1:9431/api/shutdown >nul 2>nul && ping -n 4 127.0.0.1 >nul)

echo(
if defined PSBAD goto kill_fallback
set "PS1=$d=$env:PCGPAT; $a=$env:PCGARG; $n=$env:PCGNAMES -split ','; $c=0; $r=0;"
set "PS1=%PS1% for($r=0;$r -lt 3;$r++){ $g=@(); if(Get-Command Get-CimInstance -EA SilentlyContinue){$g=@(Get-CimInstance Win32_Process)}elseif(Get-Command Get-WmiObject -EA SilentlyContinue){$g=@(Get-WmiObject Win32_Process)};"
set "PS1=%PS1% $anc=@($PID); for($h=0;$h -lt 8;$h++){ $cur=$anc[($anc.Count-1)]; $nx=0; foreach($x in $g){ if($x.ProcessId -eq $cur){$nx=$x.ParentProcessId} }; if($nx -eq 0){break}; $anc+=$nx };"
set "PS1=%PS1% $m=@(); foreach($p in $g){ if(($n -contains $p.Name) -and (($p.ExecutablePath -like $d) -or ($p.CommandLine -like $a)) -and ($anc -notcontains $p.ProcessId)){$m+=$p} };"
set "PS1=%PS1% if($m.Count -eq 0){break};"
set "PS1=%PS1% foreach($p in $m){ Stop-Process -Id $p.ProcessId -Force -EA SilentlyContinue; $c=$c+1 }; Start-Sleep -Milliseconds 700 };"
set "PS1=%PS1% Write-Host ('已结束 ' + $c + ' 个占用进程（试了 ' + ($r+1) + ' 轮），等几秒让文件句柄散掉。')"
call :ps "%PS1%"
ping -n 4 127.0.0.1 >nul
goto delete

:kill_fallback
for /f "tokens=5" %%P in ('netstat -ano 2^>nul ^| findstr /c:":9431" ^| findstr /i /c:"listening"') do taskkill /f /pid %%P >nul 2>nul
echo 已按端口尝试结束后端。
ping -n 4 127.0.0.1 >nul

rem ------------------------------------------------------------
rem 删目录：先普通删试几轮（刚杀掉的进程句柄要一点时间才散），
rem 还不行就用空目录镜像清空，最后再试几轮
rem ------------------------------------------------------------
:delete
set "TRIES=0"
:del_try
rd /s /q "%TARGET%" 2>nul
if not exist "%TARGET%\" goto deleted
set /a TRIES+=1
if %TRIES% GEQ 5 goto del_mirror
ping -n 3 127.0.0.1 >nul
goto del_try

:del_mirror
echo 普通删除没删干净，改用空目录镜像清空...
set "EMPTY=%TEMP%\pcg_empty_%RANDOM%"
mkdir "%EMPTY%" 2>nul
robocopy "%EMPTY%" "%TARGET%" /MIR /R:1 /W:1 /NFL /NDL /NJH /NJS >nul
set "TRIES=0"
:del_try2
rd /s /q "%TARGET%" 2>nul
if not exist "%TARGET%\" goto del_done
set /a TRIES+=1
if %TRIES% GEQ 4 goto del_fail
ping -n 3 127.0.0.1 >nul
goto del_try2
:del_done
rd /q "%EMPTY%" 2>nul
goto deleted

:del_fail
rd /q "%EMPTY%" 2>nul
rem 剩下的到底是文件，还是一个只是没散掉的空目录壳。
rem 这里不能用 for /f ('dir /s | find /c')：目录处于延迟删除状态时那条管道会挂死。
set "ANYFILE="
for /r "%TARGET%" %%F in (*) do if not defined ANYFILE set "ANYFILE=%%~fF"
if not defined ANYFILE goto del_shell
if not defined PCGSRC goto del_real
if not "%ANYFILE%"=="%PCGSRC%" goto del_real
echo(
echo 【完成】目录里只剩这一个正在运行的脚本： %ANYFILE%
echo 窗口一关它就能删了——把这个文件拖进回收站，目录就干净了。
goto finish

:del_shell
echo(
echo 【完成】文件已删光，只剩一个空目录壳： %TARGET%
echo 这是 Windows 的延迟删除：谁把这里当成当前目录，目录就还钉着，句柄一放它自己就没了。
if defined PSBAD goto shell_note
call :listholders
:shell_note
echo 后台再排一次清理，30 秒后自动执行并自己关掉，不用管它。
set "LATE=%TEMP%\pcg_late_%RANDOM%.bat"
> "%LATE%" echo @ping -n 31 127.0.0.1 ^>nul
>> "%LATE%" echo @rd /s /q "%TARGET%"
>> "%LATE%" echo @(goto^) 2^>nul ^& del /q "%%~f0" ^& exit
start "" /min "%LATE%"
goto finish

:del_real
echo(
echo 【没删干净】还剩文件，比如这一个：
echo   %ANYFILE%
if defined PSBAD goto leftover_hint
call :listholders
:leftover_hint
echo 一般是这几种：在这个目录里开过命令行窗口、资源管理器停在这、VS Code 把它当工作区打开了。
echo 关掉那些窗口再跑一次；实在不行重启电脑后再双击本文件，重启后没人占用，一删就没。
goto finish

:deleted
echo(
echo 【完成】已删除 %TARGET%
echo(
echo 顺手提醒（本脚本不动这两处，指向旧目录的入口会变成坏的）：
echo   - VS Code：扩展里搜 ai-floater 卸载，否则右键菜单点了会报找不到工具目录。
echo   - VS2019：菜单 工具(T) 到 外部工具(E)，把指向旧路径的那条删掉。
echo(
echo 装新版本：解压到本地短路径（如 D:\Tools\pattern-codegen），别在压缩软件里直接双击运行，
echo 然后双击新目录里的 启动浮窗.bat。

:finish
echo(
if not defined YESFLAG set /p "_=按回车关闭窗口_"
cd /d "%TEMP%"
rem (goto) 先退出批处理上下文，cmd 才放开手里那个 .bat 的句柄；这时已经不在批处理里了，
rem 收尾要用 exit 而不是 exit /b，否则 start 开出来的 cmd /K 窗口会一直赖着不关。
if not defined PCGWORK goto bye
(goto) 2>nul & rd /s /q "%PCGWORK%" & exit
:bye
(goto) 2>nul & exit

rem ------------------------------------------------------------
rem 工具段：跑一段 PowerShell（脚本从 %1 来，里面一律用单引号，避开批处理转义）
rem ------------------------------------------------------------
:ps
powershell -NoProfile -ExecutionPolicy Bypass -Command %1
exit /b

rem 列出还跟这个目录沾边的进程（自己和自己那个 cmd 不算），用来解释为什么还剩东西
:listholders
set "PS1=$d=$env:PCGPAT; $a=$env:PCGARG;"
set "PS1=%PS1% $g=@(); if(Get-Command Get-CimInstance -EA SilentlyContinue){$g=@(Get-CimInstance Win32_Process)}elseif(Get-Command Get-WmiObject -EA SilentlyContinue){$g=@(Get-WmiObject Win32_Process)};"
set "PS1=%PS1% $anc=@($PID); for($h=0;$h -lt 8;$h++){ $cur=$anc[($anc.Count-1)]; $nx=0; foreach($x in $g){ if($x.ProcessId -eq $cur){$nx=$x.ParentProcessId} }; if($nx -eq 0){break}; $anc+=$nx };"
set "PS1=%PS1% foreach($p in $g){ if(($anc -notcontains $p.ProcessId) -and (($p.ExecutablePath -like $d) -or ($p.CommandLine -like $a))){ Write-Host ('   还沾边的进程 PID ' + $p.ProcessId + '  ' + $p.Name) } };"
call :ps "%PS1%"
exit /b
