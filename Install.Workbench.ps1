# Optional offline-workbench integration. The Skill installer itself needs no Python.
function Update-LocalWorkbench([string]$BundleRoot, [string]$UserArea) {
    $embedded = Join-Path $BundleRoot 'Runtime\python.exe'
    $python = if (Test-Path -LiteralPath $embedded -PathType Leaf -ErrorAction Stop) {
        [pscustomobject]@{Source=$embedded}
    } else {
        Get-Command python -ErrorAction SilentlyContinue
    }
    if (-not $python) {
        $message = '主 Skill 已安装；自动整合 Wiki 需要 Python 3.10+。仍可打开发行包 MANUAL.html，安装 Python 后重运行安装器即可接入已有附属包。'
        $completionWarnings.Add($message); Write-Warning $message
        return
    }
    $runtime = Join-Path $BundleRoot 'maintenance/workbench_runtime.py'
    try {
        $output = & $python.Source -B -X utf8 $runtime setup --source $BundleRoot --user-area $UserArea --install-runtime 2>&1
        $code = $LASTEXITCODE
    } catch {
        $output = @($_.Exception.Message)
        $code = 1
    }
    if ($code -ne 0) {
        $message = '主 Skill 已安装，工作台更新未完成；保留现有资料。详情：' + ($output -join ' ')
        $completionWarnings.Add($message); Write-Warning $message
    } else {
        Write-Host ('本机总 Wiki：' + (Join-Path $UserArea 'workbench/MANUAL.html'))
        Write-Host ('包管理启动：' + (Join-Path $UserArea 'Open-Workbench.cmd'))
        if ($wantShortcut) {
            try {
                $script:shortcutResult = New-AuthoringShortcut $BundleRoot $UserArea
                if ($script:shortcutResult -in @('created','current')) { Write-Host '桌面入口已就绪 · LetsGal 创作工作台' }
            } catch {
                $script:shortcutResult = 'warning'
                $message = '工作台已安装。未能创建桌面快捷方式，可用 Open-Workbench.cmd 打开。' + $_.Exception.Message
                $completionWarnings.Add($message)
                Write-Warning $message
            }
        }
    }
}
