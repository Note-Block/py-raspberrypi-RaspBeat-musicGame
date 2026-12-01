# 一键运行 FPGA 仿真（需要已安装 Vivado）
#
# 用法：
#   .\run_sim.ps1                # 跑全部 tb，最后给出汇总
#   .\run_sim.ps1 tb_demo_top    # 只跑一个
#   .\run_sim.ps1 -KeepWork      # 保留编译产物（默认放 %TEMP%\raspbeat_sim）
#
# 说明：仿真产物不会写进仓库（仓库里只有源码），中间文件默认放临时目录。

param(
    [string]$Test = "",
    [switch]$KeepWork,
    [string]$VivadoBin = ""
)

$ErrorActionPreference = "Stop"
$repo   = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)   # fpga/../ = 仓库根
$srcDir = Join-Path $repo "fpga\src"
$tbDir  = Join-Path $repo "fpga\tests"

function Find-VivadoBin {
    param([string]$Hint)
    if ($Hint) {
        if (Test-Path (Join-Path $Hint "xvlog.bat")) { return $Hint }
        throw "指定的 VivadoBin 下没有 xvlog.bat: $Hint"
    }
    if ($env:VIVADO_BIN -and (Test-Path (Join-Path $env:VIVADO_BIN "xvlog.bat"))) {
        return $env:VIVADO_BIN
    }
    $cmd = Get-Command xvlog -ErrorAction SilentlyContinue
    if ($cmd) { return (Split-Path -Parent $cmd.Source) }
    foreach ($root in @("D:\Xilinx", "C:\Xilinx", "E:\Xilinx", "F:\Xilinx")) {
        if (-not (Test-Path $root)) { continue }
        $found = Get-ChildItem $root -Directory -ErrorAction SilentlyContinue |
            ForEach-Object { Join-Path $_.FullName "Vivado\bin" } |
            Where-Object { Test-Path (Join-Path $_ "xvlog.bat") } |
            Sort-Object -Descending | Select-Object -First 1
        if ($found) { return $found }
    }
    throw "找不到 Vivado 的 xvlog。请把 Vivado 的 bin 目录加到 PATH，或设置 VIVADO_BIN 环境变量。"
}

$bin = Find-VivadoBin -Hint $VivadoBin
Write-Host "Vivado bin : $bin"

$work = Join-Path $env:TEMP "raspbeat_sim"
if (Test-Path $work) { Remove-Item -Recurse -Force $work }
New-Item -ItemType Directory -Force -Path $work | Out-Null

# 设计源：fpga/src 下的全部 .v（legacy 调试 tb 与 tests 目录都不参与）
$srcs = Get-ChildItem $srcDir -Recurse -Filter *.v |
        Where-Object { $_.Name -notlike "tb_*" } | ForEach-Object { $_.FullName }
Write-Host "设计源     : $($srcs.Count) 个 .v"

# 仿真源
$tbs = if ($Test) {
    Get-ChildItem $tbDir -Filter "$Test.v" -ErrorAction SilentlyContinue
} else {
    Get-ChildItem $tbDir -Filter "tb_*.v"
}
if (-not $tbs) { throw "没找到要跑的 tb（$tbDir）" }

Push-Location $work
try {
    & (Join-Path $bin "xvlog.bat") @($srcs + ($tbs | ForEach-Object { $_.FullName })) *> "$work\compile.log"
    if ($LASTEXITCODE -ne 0) {
        Write-Host "编译失败，错误摘要：" -ForegroundColor Red
        Select-String -Path "$work\compile.log" -Pattern "ERROR" | Select-Object -First 15 | ForEach-Object { $_.Line }
        exit 1
    }
    Write-Host "编译通过" -ForegroundColor Green

    $results = @()
    foreach ($tb in $tbs) {
        $name = $tb.BaseName
        Write-Host ""
        Write-Host "=========== $name ===========" -ForegroundColor Cyan

        & (Join-Path $bin "xelab.bat") $name -s $name --debug typical *> "$work\xelab_$name.log"
        if ($LASTEXITCODE -ne 0) {
            Write-Host " elaboration 失败" -ForegroundColor Red
            Select-String -Path "$work\xelab_$name.log" -Pattern "ERROR" | Select-Object -First 8 | ForEach-Object { $_.Line }
            $results += [pscustomobject]@{ Test = $name; Result = "ELAB FAIL" }
            continue
        }

        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        $out = & (Join-Path $bin "xsim.bat") $name -R 2>&1
        $sw.Stop()
        $out | Set-Content "$work\xsim_$name.log"
        $out | ForEach-Object { Write-Host $_ }

        $verdict = ($out | Select-String -Pattern "SIM PASS|^\s*PASS|FAILED|SIM FAIL|SIM TIMEOUT" | Select-Object -Last 1)
        $text = if ($verdict) { $verdict.Line.Trim() } else { "(无结论行)" }
        $results += [pscustomobject]@{
            Test   = $name
            Result = $text
            Sec    = [math]::Round($sw.Elapsed.TotalSeconds, 1)
        }
    }

    Write-Host ""
    Write-Host "================ 汇总 ================" -ForegroundColor Cyan
    $results | Format-Table -AutoSize | Out-String | Write-Host
    $bad = $results | Where-Object { $_.Result -match "FAIL|TIMEOUT|无结论" }
    if ($bad) { Write-Host "有 $($bad.Count) 个 tb 未通过" -ForegroundColor Red; exit 1 }
    Write-Host "全部通过" -ForegroundColor Green
}
finally {
    Pop-Location
    if (-not $KeepWork) { Remove-Item -Recurse -Force $work -ErrorAction SilentlyContinue }
    else { Write-Host "编译产物保留在: $work" }
}
