# Shared by the installer and the optional WPF dialog. No network or global registration.
function Read-AuthoringIcon([string]$BundleRoot) {
    $asset = Join-Path $BundleRoot 'maintenance\authoring.ico.b64'
    Assert-OptionalFile $asset
    $data = [Convert]::FromBase64String([IO.File]::ReadAllText($asset))
    $digest = [Security.Cryptography.SHA256]::Create()
    try { $hash = [BitConverter]::ToString($digest.ComputeHash($data)).Replace('-','').ToLowerInvariant() }
    finally { $digest.Dispose() }
    if ($hash -ne '2b8b270f6eb42dd5b1e674e63168688977e941d4c2540e1d3e1ddc7e3007a4ff') { throw '工作台图标校验失败，请重新完整解压。' }
    return [pscustomobject]@{Hash=$hash; Bytes=$data}
}

function Publish-AuthoringDesktopItem([string]$Path) {
    # Explorer can miss a .lnk moved into place after WScript.Shell saved it under a temporary name.
    # Announce only the final item. Do not refresh the whole view or change the desktop layout.
    try {
        if (-not ('LetsGal.Authoring.DesktopEvents' -as [type])) {
            Add-Type -Namespace LetsGal.Authoring -Name DesktopEvents -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("shell32.dll", CharSet=System.Runtime.InteropServices.CharSet.Unicode, ExactSpelling=true)]
public static extern void SHChangeNotify(int change, uint flags, string path, System.IntPtr unused);
'@
        }
        # SHCNF_PATHW | SHCNF_FLUSH, SHCNE_CREATE followed by SHCNE_UPDATEITEM.
        [LetsGal.Authoring.DesktopEvents]::SHChangeNotify(2, 0x1005, $Path, [IntPtr]::Zero)
        [LetsGal.Authoring.DesktopEvents]::SHChangeNotify(0x2000, 0x1005, $Path, [IntPtr]::Zero)
    } catch {
        $message = '快捷方式已保存，未能通知桌面显示。若图标没有出现，请在桌面按 F5。'
        $completionWarnings.Add($message)
        Write-Warning $message
    }
}

function New-AuthoringShortcut([string]$BundleRoot, [string]$UserArea) {
    # The shortcut belongs to the installed workbench, not the extracted kit or an individual Skill.
    $root = Full-Path ([IO.Path]::GetDirectoryName($UserArea))
    $actual = [Environment]::GetFolderPath('UserProfile')
    if ($actual -and $root -eq (Full-Path $actual)) {
        $folder = [Environment]::GetFolderPath('DesktopDirectory')
        if (-not $folder) { throw '找不到当前用户的桌面。' }
    } else {
        # Alternate homes never fall back to the signed-in user's desktop.
        $folder = Join-Path $root 'Desktop'
        if (-not [IO.Directory]::Exists($folder)) { return 'no_desktop' }
    }
    $folder = Full-Path $folder
    Assert-OrdinaryPath $folder
    $wb = Join-Path $UserArea 'workbench'
    $app = Join-Path $wb 'current'
    $program = Join-Path $wb 'Runtime-31411-a1\pythonw.exe'
    $entry = Join-Path $app 'portable.py'
    $runtimeFile = Join-Path $BundleRoot 'maintenance\runtime-files.json'
    $source = Join-Path $BundleRoot 'maintenance\portable.py'
    foreach ($item in @($program,$entry,$runtimeFile,$source)) {
        Assert-OptionalFile $item
        if (-not [IO.File]::Exists($item)) { throw '工作台或运行库不完整。' }
    }
    $runtime = [IO.File]::ReadAllText($runtimeFile) | ConvertFrom-Json
    if ((Get-FileHash -LiteralPath $program -Algorithm SHA256).Hash -ne $runtime.files.'pythonw.exe' -or
        (Get-FileHash -LiteralPath $entry -Algorithm SHA256).Hash -ne (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash) {
        throw '工作台启动文件与安装包不符。'
    }
    $image = Read-AuthoringIcon $BundleRoot
    $icon = Join-Path $wb ('Authoring-' + $image.Hash.Substring(0,12) + '.ico')
    $link = Join-Path $folder 'LetsGal 创作工作台.lnk'
    Assert-OptionalFile $icon
    Assert-OptionalFile $link
    $options = '-B -X utf8 "' + $entry + '"'
    $shell = New-Object -ComObject WScript.Shell
    function Test-AuthoringLink([string]$Path) {
        $s = $shell.CreateShortcut($Path)
        return ($s.TargetPath -eq $program -and $s.Arguments -ceq $options -and $s.WorkingDirectory -eq $app -and
            ($s.IconLocation -replace ',\s*0$', '') -eq $icon)
    }
    $exists = [IO.File]::Exists($link)
    if ($exists -and -not (Test-AuthoringLink $link)) { throw '桌面已有同名快捷方式，已保留原文件。' }
    if (-not [IO.File]::Exists($icon)) {
        $stream = [IO.File]::Open($icon,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
        try { $stream.Write($image.Bytes,0,$image.Bytes.Length); $stream.Flush($true) }
        finally { $stream.Dispose() }
    }
    if ((Get-FileHash -LiteralPath $icon -Algorithm SHA256).Hash -ne $image.Hash) { throw '已保留本机不同的图标文件。' }
    if ($exists) {
        Publish-AuthoringDesktopItem $link
        return 'current'
    }
    $temp = Join-Path $folder ('.LetsGal-' + [Guid]::NewGuid().ToString('N') + '.lnk')
    $saved = $false
    try {
        $s = $shell.CreateShortcut($temp)
        $s.TargetPath = $program
        $s.WorkingDirectory = $app
        $s.Arguments = $options
        $s.Description = 'LetsGal 创作工作台'
        $s.IconLocation = $icon + ',0'
        $s.Save()
        $saved = $true
        if (-not (Test-AuthoringLink $temp)) { throw '快捷方式校验失败。' }
        Assert-OptionalFile $link
        [IO.File]::Move($temp,$link)
        $saved = $false
        if (-not (Test-AuthoringLink $link)) { throw '桌面快捷方式读取失败。' }
        Publish-AuthoringDesktopItem $link
        return 'created'
    } finally {
        if ($saved -and [IO.File]::Exists($temp)) { [IO.File]::Delete($temp) }
    }
}
