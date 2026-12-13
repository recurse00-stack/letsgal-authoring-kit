# Windows PowerShell 5.1 / PowerShell 7. No downloads or administrator access.
[CmdletBinding()]
param(
    [ValidateSet('Install','Check','Uninstall')][string]$Action = 'Install',
    [ValidateSet('Codex','Claude','Cursor','Copilot','DSH','Manual')][string]$Harness,
    [ValidateSet('User','Project')][string]$Scope,
    [ValidateSet('stable','beta')][string]$Channel,
    [string]$StudioVersion,
    [string]$ProjectPath,
    [string]$SkillsDirectory,
    [string]$DshHome,
    [string]$UserHome = [Environment]::GetFolderPath('UserProfile'),
    [switch]$NonInteractive,
    [switch]$DesktopShortcut,
    [switch]$NoDesktopShortcut,
    [switch]$ReplaceModified
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0
$SkillName = 'letsgal-authoring'
$Owner = 'letsgal-authoring-kit'
$Utf8 = New-Object System.Text.UTF8Encoding($false)
$operationLock = $null
$completionWarnings = New-Object 'System.Collections.Generic.List[string]'

. (Join-Path $PSScriptRoot 'Import.Paths.ps1')
. (Join-Path $PSScriptRoot 'Import.Preflight.ps1')
. (Join-Path $PSScriptRoot 'Risk.Notice.ps1')
. (Join-Path $PSScriptRoot 'Install.Desktop.ps1')
. (Join-Path $PSScriptRoot 'Install.Workbench.ps1')
$script:shortcutResult = 'not_requested'
function Save-InstallerSettings {
    $values = @{Harness=$Harness;Scope=$Scope;Channel=$preview.Channel;ProjectPath=$ProjectPath;SkillsDirectory=$SkillsDirectory;DshHome=$DshHome}
    # Preserve old settings byte for byte when the enabled default is unchanged.
    if ($fullKit -and (-not $wantShortcut -or $previous.DesktopShortcut)) {
        $values.DesktopShortcut = if ($wantShortcut) { 'yes' } else { 'no' }
    }
    Write-CompletionRecord $stateFile $values -Replace
}
function Ensure-Directory([string]$Path) {
    Assert-OrdinaryPath $Path
    [void][IO.Directory]::CreateDirectory($Path)
}
function Initialize-UserArea([string]$HomeRoot) {
    $area = Resolve-UserArea $HomeRoot
    foreach ($dir in @($area.Root,$area.Preferences,$area.Plugins)) { Ensure-Directory $dir }
    # Legacy preferences remain active; never create an empty file that shadows them.
    if (-not (Test-Path -LiteralPath $area.Profile)) {
        $initial = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'templates/personal/user.md'))
        $bytes = $Utf8.GetBytes($initial)
        $stream = $null
        try {
            $stream = [IO.File]::Open($area.Profile,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write)
            $stream.Write($bytes,0,$bytes.Length)
        } catch [IO.IOException] {
            # Another Agent may have created it concurrently. Do not truncate or replace it.
            if ($stream -or -not (Test-Path -LiteralPath $area.Profile -PathType Leaf)) { throw }
            Assert-OptionalFile $area.Profile
        } finally { if ($stream) { $stream.Dispose() } }
    }
    Initialize-PersonalPages $area
}
function Initialize-PersonalPages($Area) {
    foreach ($name in @('memory.md','guide.md')) {
        $target = Join-Path $Area.Preferences $name
        Assert-OptionalFile $target
        if (-not (Test-Path -LiteralPath $target)) {
            $bytes = [IO.File]::ReadAllBytes((Join-Path $PSScriptRoot ('templates/personal/' + $name)))
            $stream = [IO.File]::Open($target,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write)
            try { $stream.Write($bytes,0,$bytes.Length) } finally { $stream.Dispose() }
        }
    }
    $statePath = Join-Path $Area.Preferences 'package-state.json'
    Assert-OptionalFile $statePath
    if (-not (Test-Path -LiteralPath $statePath)) { Write-Json $statePath @{schema=1;kind='letsgal-personal-state';enabled=$true;show_when_paused=$false} }
}
function Write-Json([string]$Path, $Value, [switch]$Replace) {
    Assert-OptionalFile $Path
    # Replace the directory entry, not the existing file's bytes: a hard link must
    # never turn installer state into a write to another user-owned file.
    $output = $Path
    if ($Replace) { $output = $Path + '.' + [Guid]::NewGuid().ToString('N') + '.tmp' }
    $created = $false
    $stream = $null
    try {
        $bytes = $Utf8.GetBytes(($Value | ConvertTo-Json -Depth 12))
        $stream = [IO.File]::Open($output,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
        $created = $true
        $stream.Write($bytes,0,$bytes.Length)
        $stream.Flush($true)
        $stream.Dispose(); $stream = $null
        if ($Replace) {
            Assert-OptionalFile $Path
            if (Test-Path -LiteralPath $Path) { [IO.File]::Replace($output,$Path,[NullString]::Value) }
            else { [IO.File]::Move($output,$Path) }
        }
    } finally {
        if ($stream) { $stream.Dispose() }
        if ($Replace -and $created -and [IO.File]::Exists($output)) { [IO.File]::Delete($output) }
    }
}
function Write-CompletionRecord([string]$Path, $Value, [switch]$Replace) {
    try {
        if ($Replace -and (Test-Path -LiteralPath $Path -PathType Leaf -ErrorAction Stop)) {
            Assert-OptionalFile $Path
            $saved = [IO.File]::ReadAllText($Path) | ConvertFrom-Json -ErrorAction Stop
            if ($saved -isnot [pscustomobject]) { throw 'Unknown installer settings format.' }
            $same = $true
            foreach ($name in $Value.Keys) {
                $field = $saved.PSObject.Properties[$name]
                if ($null -eq $field -or [string]$field.Value -cne [string]$Value[$name]) { $same = $false }
            }
            # Keep formatting, byte order mark and additional local fields when choices have not changed.
            if ($same) { return }
            foreach ($field in $saved.PSObject.Properties) {
                if (-not $Value.ContainsKey($field.Name)) { $Value[$field.Name] = $field.Value }
            }
        }
        Write-Json $Path $Value -Replace:$Replace
    }
    catch {
        $message = "技能文件操作已完成，但未能保存安装器选项或日志：$Path。原记录保留；下次请重新核对所选位置。原因：$($_.Exception.Message)"
        $completionWarnings.Add($message)
        Write-Warning $message
    }
}
function Confirm-Replacement([string]$Reason) {
    if ($ReplaceModified) { return }
    if ($NonInteractive) { throw "Existing content differs or is unmanaged; no changes made. $Reason" }
    Write-Host $Reason -ForegroundColor Yellow
    Write-Host '原目录会完整移到备份；个人配置保留。建议先将 Skill 内特调迁到 user.md。'
    if ((Read-Host '输入 BACKUP-AND-REPLACE 才继续，其他输入取消') -cne 'BACKUP-AND-REPLACE') {
        throw 'Cancelled; original content preserved.'
    }
}

$previousConsoleEncoding = $null
try {
    # Headless hosts may inherit a legacy code page. Keep redirected JSON and paths intact.
    if ($NonInteractive -and [Console]::IsOutputRedirected -and [Console]::OutputEncoding.CodePage -ne 65001) {
        $previousConsoleEncoding = [Console]::OutputEncoding
        [Console]::OutputEncoding = $Utf8
    }
    $notice = Get-RiskNotice
    Write-Host ('使用前请阅读 [' + $notice.Version + ']：' + $notice.Summary) -ForegroundColor Yellow
    Write-Host $notice.Legal
    Write-Host ('完整说明：' + $notice.Path)
    $noticeRecord = @{version=$notice.Version;sha256=$notice.Sha256;channel='installer_console';acknowledgement='not_collected'}
    $homeRoot = Full-Path $UserHome
    if (-not (Test-Path -LiteralPath $homeRoot -PathType Container) -or $homeRoot -eq [IO.Path]::GetPathRoot($homeRoot).TrimEnd('\')) {
        throw 'UserHome must be an existing user directory, not a drive root.'
    }
    Assert-OrdinaryPath $homeRoot
    $userArea = Resolve-UserArea $homeRoot
    $profileRoot = $userArea.Root
    $profileFile = $userArea.Profile
    $pluginsRoot = $userArea.Plugins
    $stateFile = Join-Path $profileRoot 'installer-state.json'
    Assert-OrdinaryPath $profileRoot
    Assert-OptionalFile $profileFile
    Assert-OptionalFile $stateFile
    $previous = Read-InstallerChoices $stateFile
    if ($DesktopShortcut -and $NoDesktopShortcut) { throw '请只选择一种桌面快捷方式选项。' }
    $fullKit = Test-Path -LiteralPath (Join-Path $PSScriptRoot 'Runtime\pythonw.exe') -PathType Leaf
    $wantShortcut = $fullKit -and -not $NoDesktopShortcut -and ($DesktopShortcut -or $previous.DesktopShortcut -ne 'no')
    $index = Read-Json (Join-Path $PSScriptRoot 'bundle.json')
    if ($index.schema -eq 2 -and -not $Channel) {
        if ($NonInteractive) { throw 'Channel is required: use -Channel stable or -Channel beta. No files changed.' }
        $choice = Read-Host '选择目标工程的引擎通道：1 正式版，2 Beta（必选）'
        if ($choice -eq '1') { $Channel = 'stable' }
        elseif ($choice -eq '2') { $Channel = 'beta' }
        else { throw '请选择正式版或 Beta；原文件保留。' }
    }
    if (-not $Harness) {
        if ($NonInteractive) { throw 'Harness is required in non-interactive mode.' }
        Write-Host 'LetsGal 创作与协作 - 独立社区技能安装器' -ForegroundColor Cyan
        Write-Host '1 Codex   2 Claude Code   3 Cursor   4 GitHub Copilot   5 DSH   6 自选技能目录'
        $choice = Read-Host '选择工具（回车沿用上次选择；首次默认 Codex）'
        $names = @('Codex','Claude','Cursor','Copilot','DSH','Manual')
        if ($choice -eq '' -and $previous -and $previous.Harness -in $names) { $Harness = $previous.Harness }
        elseif ($choice -eq '') { $Harness = 'Codex' }
        elseif ($choice -match '^[1-6]$') { $Harness = $names[[int]$choice - 1] }
        else { throw 'Invalid selection.' }
    }
    if (-not $Scope) {
        if ($NonInteractive) { $Scope = 'User' }
        else {
            $default = 'User'
            if ($previous -and $previous.Scope -in @('User','Project')) { $default = $previous.Scope }
            $answer = Read-Host "安装范围：1 个人所有工程，2 当前工程（回车沿用 $default）"
            if ($answer -eq '') { $Scope = $default }
            elseif ($answer -eq '1') { $Scope = 'User' }
            elseif ($answer -eq '2') { $Scope = 'Project' }
            else { throw 'Invalid scope.' }
        }
    }
    if ($Scope -eq 'Project' -and $Harness -ne 'Manual') {
        if (-not $ProjectPath -and -not $NonInteractive) {
            $prompt = '输入工程绝对路径'
            if ($previous -and $previous.ProjectPath) { $prompt += "（回车沿用 $($previous.ProjectPath)）" }
            $ProjectPath = Read-Host $prompt
            if (-not $ProjectPath -and $previous) { $ProjectPath = $previous.ProjectPath }
        }
    }
    if ($Harness -eq 'Manual') {
        if (-not $SkillsDirectory -and -not $NonInteractive) {
            $SkillsDirectory = Read-Host '输入 AI 工具的 skills 根目录绝对路径（不要包含技能名称）'
            if (-not $SkillsDirectory -and $previous -and $previous.Harness -eq 'Manual') { $SkillsDirectory = $previous.SkillsDirectory }
        }
    }
    if ($Harness -eq 'DSH' -and $Scope -eq 'User' -and -not $DshHome -and -not $NonInteractive) {
        $defaultDsh = (Get-DshHomeInfo '' $homeRoot).Path
        if ($previous -and $previous.PSObject.Properties['DshHome'] -and $previous.DshHome) { $defaultDsh = $previous.DshHome }
        $DshHome = Read-Host "DSH 数据目录（回车使用 $defaultDsh）"
        if (-not $DshHome) { $DshHome = $defaultDsh }
    }
    $destination = Resolve-SkillDestination $Harness $Scope $homeRoot $ProjectPath $SkillsDirectory $DshHome
    $skillsRoot = $destination.SkillsRoot
    $scopeRoot = $destination.ScopeRoot
    $target = $destination.Target
    if ($destination.DshHome) { $DshHome = $destination.DshHome }
    $preview = Get-InstallPreview -BundleRoot $PSScriptRoot -Destination $destination -UserHome $homeRoot -Channel $Channel -ValidateBundle:($Action -eq 'Install')
    $bundle = $preview.BundleRoot
    $source = $preview.Source
    $backupRoot = $preview.BackupRoot
    $manifest = $preview.Manifest
    $expected = $preview.Expected
    # Explicit first-use version gate, before locks, backups or user-area creation.
    if ($Action -eq 'Install' -and $PSBoundParameters.ContainsKey('StudioVersion')) {
        if ([string]::IsNullOrWhiteSpace($StudioVersion) -or $StudioVersion -notmatch '^[0-9][a-zA-Z0-9.+-]{0,79}$') {
            throw 'STUDIO_IDENTITY_REQUIRED  请核对 Studio 完整版本，未安装。'
        }
        $verifyPython = Join-Path $PSScriptRoot 'Runtime\python.exe'
        if (-not (Test-Path -LiteralPath $verifyPython -PathType Leaf)) {
            $verifyPython = (Get-Command python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
        }
        $inspector = Join-Path $source 'scripts\inspect_version.py'
        Assert-OrdinaryPath $inspector
        $report = & $verifyPython -I -B -X utf8 $inspector --studio-version $StudioVersion --gate
        $inspectExit = $LASTEXITCODE
        if ($inspectExit -eq 2) {
            throw 'STUDIO_CHANNEL_MISMATCH  请核对实际版本与所选通道，必要时更换安装包。未安装。'
        }
        if ($inspectExit -ne 0) { throw 'STUDIO_CHECK_FAILED  版本检查未能完成。未安装。' }
        $decision = ($report -join "`n") | ConvertFrom-Json
        if ($decision.operation_gate.state -ne 'matched' -or $decision.skill_channel -ne $preview.Channel) {
            throw 'STUDIO_CHANNEL_MISMATCH  版本或通道不匹配。未安装。'
        }
    }
    if ($Action -ne 'Check') {
        Ensure-Directory $backupRoot
        $lockPath = Join-Path $backupRoot 'installer.lock'
        Assert-OptionalFile $lockPath
        try { $operationLock = [IO.File]::Open($lockPath,[IO.FileMode]::OpenOrCreate,[IO.FileAccess]::ReadWrite,[IO.FileShare]::None) }
        catch { throw 'Another installer may be using this location, or its lock cannot be opened. Close the other installer or check folder access; no skill files changed.' }
    }
    Write-Host "目标：$target"
    Write-Host "所选通道：$($preview.Channel)；已安装通道：$($preview.InstalledChannel)"
    Write-Host "保留个人偏好：$profileFile"
    Write-Host "保留插件资料：$pluginsRoot"
    if ($destination.Note) { Write-Host $destination.Note }
    foreach ($other in @('.agents','.claude','.cursor','.codex','.github','.copilot','.dsh')) {
        $candidate = Join-Path (Join-Path (Join-Path $scopeRoot $other) 'skills') $SkillName
        if ($candidate -ne $target -and (Test-Path -LiteralPath $candidate)) {
            $message = "发现另一份技能：$candidate。已保留；请核对 Agent 实际读取的入口，避免重复调度。"
            $completionWarnings.Add($message)
            Write-Warning $message
        }
    }
    # Re-read after taking the install/uninstall lock. Check remains read-only.
    $preview = Get-InstallPreview -BundleRoot $PSScriptRoot -Destination $destination -UserHome $homeRoot -Channel $Channel
    $installed = $preview.Installed
    $receipt = $preview.Receipt
    $managed = $preview.Managed
    $clean = $preview.Clean
    $currentMap = $preview.CurrentMap
    if ($Action -eq 'Check') {
        [ordered]@{action='check';channel=$preview.Channel;installed_channel=$preview.InstalledChannel;installed=$installed;managed=$managed;unchanged=$clean;target=$target;profile=$profileFile;plugins=$pluginsRoot;ai_loaded='not_tested';installed_version=$preview.InstalledVersion;bundle_version=$preview.BundleVersion;installed_revision=$preview.InstalledRevision;bundle_revision=$preview.BundleRevision;status=$preview.Status;matches_bundle=($preview.Status -eq 'current');completion_warnings=@($completionWarnings.ToArray())} | ConvertTo-Json -Compress
        if (-not $installed -or -not $managed -or -not $clean) { exit 2 }
        exit 0
    }
    $stamp = (Get-Date -Format 'yyyyMMdd-HHmmss-fff') + '-' + [Guid]::NewGuid().ToString('N').Substring(0,8)
    if ($Action -eq 'Uninstall') {
        if (-not $installed) { throw 'Skill is not installed at this target.' }
        if (-not $managed -or -not $clean) { Confirm-Replacement "The existing skill has local edits or is unmanaged: $target" }
        if (-not $NonInteractive -and (Read-Host '卸载将把技能移到备份，保留特调。输入 YES 继续') -cne 'YES') { throw 'Cancelled.' }
        Ensure-Directory $backupRoot
        $backup = Join-Path $backupRoot ($stamp + '-uninstalled')
        Assert-OrdinaryPath $target
        if (-not (Same-Map (Tree-Map $target -SkipReceipt) $currentMap)) { throw 'Skill changed during uninstall; original left in place.' }
        [IO.Directory]::Move($target, $backup)
        Write-CompletionRecord (Join-Path $backupRoot ($stamp + '-uninstall.json')) @{target=$target;backup=$backup;profile_preserved=$profileFile;plugins_preserved=$pluginsRoot;risk_notice=$noticeRecord}
        @{action='uninstalled_to_backup';backup=$backup;profile=$profileFile;plugins=$pluginsRoot;completion_warnings=@($completionWarnings.ToArray())} | ConvertTo-Json -Compress
        exit 0
    }
    if ($installed -and (-not $managed -or -not $clean)) { Confirm-Replacement "The existing skill has local edits or is unmanaged: $target" }
    if ($managed -and $preview.InstalledChannel -eq $preview.Channel -and $preview.InstalledVersion -match '^\d+\.\d+\.\d+$' -and $preview.BundleVersion -match '^\d+\.\d+\.\d+$') {
        if ([version]$preview.InstalledVersion -gt [version]$preview.BundleVersion) { throw '已保留较新的同通道 Skill。需要回退时请先核对备份并使用单独的测试目录。' }
        if ($preview.InstalledVersion -eq $preview.BundleVersion -and $preview.BundleRevision -match '^(.*-)preview\.(\d+)$') {
            $family = $Matches[1]
            $build = [int]$Matches[2]
            if ($preview.InstalledRevision -match ('^' + [regex]::Escape($family) + 'preview\.(\d+)$')) {
                if ([int]$Matches[1] -gt $build) { throw '已保留较新的同通道修订。' }
            } elseif ($preview.InstalledRevision -notmatch '^(\d{8})-.*preview\.\d+$' -or
                    $family -notmatch '^\d{8}-' -or [string]$preview.InstalledRevision.Substring(0,8) -ge $family.Substring(0,8)) {
                throw '已保留同版本的正式版或无法确认先后顺序的修订。'
            }
        }
    }
    if ($preview.Status -eq 'current') {
        Initialize-UserArea $homeRoot
        Update-LocalWorkbench $PSScriptRoot $profileRoot
        Save-InstallerSettings
        @{action='already_current';channel=$preview.Channel;version=$manifest.version;target=$target;profile=$profileFile;plugins=$pluginsRoot;ai_loaded='not_tested';desktop_shortcut=$script:shortcutResult;risk_notice=$noticeRecord;completion_warnings=@($completionWarnings.ToArray())} | ConvertTo-Json -Compress
        exit 0
    }
    if (-not $NonInteractive -and (Read-Host '以上位置正确吗？回车安装，输入 N 取消') -match '^[Nn]') { throw 'Cancelled.' }
    Ensure-Directory $profileRoot
    Ensure-Directory $backupRoot
    $stage = Join-Path $backupRoot ($stamp + '-staging')
    Ensure-Directory $stage
    foreach ($relative in $expected.Keys) {
        $output = Join-Path $stage $relative
        Ensure-Directory ([IO.Path]::GetDirectoryName($output))
        [IO.File]::Copy((Join-Path $source $relative), $output, $false)
    }
    if (-not (Same-Map (Tree-Map $stage) $expected)) { throw 'Staging verification failed; original untouched.' }
    Write-Json (Join-Path $stage '.install-receipt.json') @{owner=$Owner;skill=$SkillName;version=$manifest.version;revision=$preview.BundleRevision;channel=$preview.Channel;installed_at=(Get-Date -Format o);files=$manifest.files;risk_notice=$noticeRecord}
    # Initialize only missing user-area items before moving any installed Skill.
    Initialize-UserArea $homeRoot
    Ensure-Directory $skillsRoot
    Assert-OrdinaryPath $target
    $backup = $null
    if ($installed) {
        # Re-read immediately before mutation, including any new files.
        if (-not (Same-Map (Tree-Map $target -SkipReceipt) $currentMap)) { throw 'Skill changed during installation; original left in place.' }
        $backup = Join-Path $backupRoot ($stamp + '-previous')
        [IO.Directory]::Move($target, $backup)
    } elseif (Test-Path -LiteralPath $target) { throw 'Target appeared during installation; nothing overwritten.' }
    $published = $false
    try {
        [IO.Directory]::Move($stage, $target)
        $published = $true
        if (-not (Same-Map (Tree-Map $target -SkipReceipt) $expected)) { throw 'Installed file verification failed.' }
    } catch {
        if ($published -and (Test-Path -LiteralPath $target)) {
            [IO.Directory]::Move($target, (Join-Path $backupRoot ($stamp + '-failed')))
        }
        if ($backup -and (Test-Path -LiteralPath $backup) -and -not (Test-Path -LiteralPath $target)) { [IO.Directory]::Move($backup, $target) }
        throw
    }
    Save-InstallerSettings
    Write-CompletionRecord (Join-Path $backupRoot ($stamp + '-install.json')) @{target=$target;previous=$backup;version=$manifest.version;channel=$preview.Channel;profile_preserved=$profileFile;plugins_preserved=$pluginsRoot;risk_notice=$noticeRecord}
    Update-LocalWorkbench $PSScriptRoot $profileRoot
    Write-Host '文件安装并校验完成。若同一外部 AI 已装其他同类创作 Skill，可在该 AI 中选择本次使用的版本并保留特调。打开新的 AI 会话，按 README 核对技能实际来源。' -ForegroundColor Green
    @{action='installed';version=$manifest.version;channel=$preview.Channel;target=$target;backup=$backup;profile=$profileFile;plugins=$pluginsRoot;ai_loaded='not_tested';desktop_shortcut=$script:shortcutResult;risk_notice=$noticeRecord;completion_warnings=@($completionWarnings.ToArray())} | ConvertTo-Json -Compress
    exit 0
} catch {
    Write-Host ("安装器停止：" + $_.Exception.Message) -ForegroundColor Red
    @{action='error';message=$_.Exception.Message;requires_backup=$_.Exception.Message.StartsWith('Existing content differs or is unmanaged;');completion_warnings=@($completionWarnings.ToArray())} | ConvertTo-Json -Compress
    exit 1
} finally {
    if ($operationLock) { $operationLock.Dispose() }
    if ($null -ne $previousConsoleEncoding) { [Console]::OutputEncoding = $previousConsoleEncoding }
}
