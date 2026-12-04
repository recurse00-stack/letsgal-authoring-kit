"""Build a new Studio 3.5 practice chapter with assets already registered in a project."""
import argparse
import json
from pathlib import Path
import uuid


def chapter(name, image, bgm, next_bgm):
    if bgm == next_bgm:
        raise ValueError("Choose two different BGM resources for the transition")
    sample = Path(__file__).with_name("选择练习.json")
    scene = json.loads(sample.read_text(encoding="utf-8-sig"))
    fresh_id = lambda: str(uuid.uuid4())
    scene["id"] = fresh_id()
    scene["name"] = name
    main = scene["fragments"][0]
    main["id"] = fresh_id()
    blocks = main["blocks"]
    group_end = next(i for i, block in enumerate(blocks) if block["type"] == "choiceEnd")
    marker = "sign-" + fresh_id()
    def command(kind, **props):
        return {"type": kind, "props": props, "content": []}

    # Keep the joint scene outside both mutually exclusive option bodies.
    blocks[group_end + 1:group_end + 1] = [
        command("updateIllustration", illustrationId=marker, poseX=75,
                placementTransitionDuration=300, placementTransitionBlocking=True),
        command("sound", soundType="BGM", uri=next_bgm, loop="true", volume="30",
                crossfade="true", fadeDuration="1600"),
        command("autoSave"),
    ]
    blocks[0:0] = [
        command("showIllustration", illustrationId=marker, image=image, poseX=25, poseY=35),
        command("sound", soundType="BGM", uri=bgm, loop="true", volume="30"),
    ]
    # A second line lets the player advance, then read the earlier checkpoint.
    blocks[-1:-1] = [
        command("removeIllustration", illustrationTargetsJson=json.dumps([marker]),
                exitMotionPreset="fade", exitMotionDuration=250),
        {"type": "narration", "props": {}, "content": [
            {"type": "text", "text": "路牌上的灯熄灭了。", "styles": {}}]},
    ]
    for block in blocks:
        block["id"] = fresh_id()
    return scene


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True, help="Existing project illustration path")
    parser.add_argument("--bgm", required=True, help="Existing first BGM URI")
    parser.add_argument("--next-bgm", required=True, help="Existing second BGM URI")
    parser.add_argument("--output", required=True, type=Path, help="New chapter JSON in a scratch folder")
    args = parser.parse_args()
    if any(not value.strip() for value in (args.image, args.bgm, args.next_bgm)):
        parser.error("Resource paths must have a value")
    if args.output.suffix.lower() != ".json":
        parser.error("The output must be a chapter .json file")
    try:
        data = chapter(args.output.stem, args.image, args.bgm, args.next_bgm)
        with args.output.open("x", encoding="utf-8", newline="\n") as dest:
            json.dump(data, dest, ensure_ascii=False, indent=2)
            dest.write("\n")
    except (ValueError, OSError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()

