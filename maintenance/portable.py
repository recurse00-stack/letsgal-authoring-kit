"""Launch the local LetsGal workbench with a private Python runtime or the system interpreter."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import workbench_runtime as w


def main():
    p = argparse.ArgumentParser(description=__doc__)
    home = HERE.parent.parent if HERE.name=='current' and HERE.parent.name=='workbench' else (
        HERE.parent if HERE.name=='workbench' else Path.home()/'.letsgal-authoring')
    p.add_argument('--user-area', type=Path, default=home)
    p.add_argument('--no-browser', action='store_true')
    p.add_argument('--check', action='store_true')
    args = p.parse_args()
    base = HERE.parent
    if args.check:
        print("LetsGal Authoring Kit")
        for line in (base/'SHA256SUMS.txt').read_text('utf-8').splitlines():
            expected, name = line.split('  ', 1)
            if w.sha(w.relative(base, name).read_bytes()) != expected:
                raise ValueError('Package checksum mismatch')
        print("  主程序和 Wiki 文件校验通过")
        files = w.runtime_files(base)
        print("  Python", sys.version.split()[0], "·", "随包运行库校验通过" if files else "本机解释器")
        if files:
            sys.path.insert(0, str(base/'channels/stable/skills/letsgal-authoring/scripts'))
            import preview_media as media
            from win_video import available
            print("  Windows 视频编码组件", "可用" if available() else "未检出，可另配 FFmpeg")
            try:
                media.audio_driver()
            except (media.Stop, OSError):
                print("  当前无法使用进程录音，仍可核对画面与素材")
            else:
                print("  进程录音组件已载入，未录制声音")
        print("  本次只读检查未连接 Studio，未启动播放，未更改用户资料。")
        return 0
    import workbench_server
    def prepare(progress):
        if (base/'bundle.json').is_file() and HERE.name == 'maintenance':
            runtime = w.relative(args.user_area,'workbench/Runtime-31411-a1')
            install = (base/'Runtime').is_dir() and not runtime.exists()
            return w.setup(base, args.user_area, install_runtime=install, progress=progress)
        return w.refresh(args.user_area, progress=progress)
    # Automation still receives a ready URL and the original cache report.
    if args.no_browser:
        return workbench_server.main(args.user_area, True, prepared=prepare(None))
    return workbench_server.main(args.user_area, prepare=prepare)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as error:
        message = '工作台未能启动。请检查是否完整解压，或是否有另一项资料操作尚未结束。\n' + str(error)
        if sys.stderr is not None:
            print(message, file=sys.stderr)
        elif sys.platform == 'win32':
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, message, 'LetsGal Authoring Kit', 16)
        sys.exit(1)
