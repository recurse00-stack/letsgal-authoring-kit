"""Exercise edit, resume, package routing and creator/AI reading behavior on isolated samples."""
import argparse
import copy
import json
from pathlib import Path
import subprocess
import sys
from build_manual import ROOT, render, Inspect, slugify
import re
from urllib.parse import unquote, urlsplit
import markdown
from run_package_checks import declaration, native, wiki
import workbench_mounts as mounts
import workbench_packages as packages
import workbench_runtime as runtime


class Results:
    def __init__(self, scratch):
        if not scratch.is_absolute() or scratch.exists():
            raise ValueError("Use a new absolute scratch path")
        scratch.mkdir(parents=True)
        self.scratch = scratch
        self.passed = []

    def check(self, name, condition):
        if not condition:
            raise AssertionError(name)
        self.passed.append(name)
        (self.scratch/"results.json").write_bytes(runtime.encode(self.passed))


def run_cli(path, args, expected=0):
    job = subprocess.run([sys.executable, "-B", "-X", "utf8", str(path), *map(str, args)],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    if job.returncode != expected:
        raise AssertionError((path.name, job.returncode, job.stdout[:500], job.stderr[:500]))
    return json.loads(job.stdout)


def destinations(result):
    """Keep checkable links within the distribution, including fragments in Skill references."""
    names=json.loads((ROOT/"release-files.json").read_bytes())["files"]
    listed={ROOT/name for name in names}
    anchors={}
    issues=[]
    checked=0
    for md in sorted(f for f in listed if f.suffix==".md"):
        for address in re.findall(r'\]\(([^)]+)\)',md.read_text("utf-8-sig")):
            url=urlsplit(address.strip("<>"))
            if url.scheme or url.netloc:
                continue
            checked+=1
            target=(md.parent/unquote(url.path)).resolve() if url.path else md
            if target not in listed:
                issues.append([md.name,address])
                continue
            if not url.fragment:
                continue
            if target not in anchors:
                body=target.read_text("utf-8-sig")
                if target.suffix==".md":
                    body=markdown.markdown(body,extensions=["toc","tables","fenced_code"],
                                           extension_configs={"toc":{"slugify":slugify}})
                anchors[target]=set(Inspect(body).ids)
            if unquote(url.fragment) not in anchors[target]:
                issues.append([md.name,address])
    if issues:
        raise AssertionError(issues)
    result.check("distribution links and anchors",checked>0)
    return checked


def edits(result, channel):
    home = result.scratch/channel
    home.mkdir()
    skill = ROOT/"channels"/channel/"skills/letsgal-authoring"
    checker = skill/"scripts/check_edit.py"
    base = json.loads((skill/"examples/选择练习.json").read_bytes())
    blocks = base["fragments"][0]["blocks"]
    idx = next(i for i, row in enumerate(blocks) if "门旁" in str(row.get("content", "")))
    line = blocks[idx]
    line["id"] = "protected-id"
    line["props"].update(voice="original.wav", extra={"locked":True, "locales":["ja","en"]})
    line["content"][0]["styles"] = {"bold":True}
    line["content"].append({"type":"action","key":"sample"})
    prefix = f"/fragments/0/blocks/{idx}"
    pointer = prefix+"/content/0/text"
    before, plan, actual = [home/(n+".json") for n in ("base", "plan", "readback")]
    before.write_bytes(runtime.encode(base))
    planned = copy.deepcopy(base)
    def target(doc):
        return doc["fragments"][0]["blocks"][idx]
    target(planned)["content"][0]["text"] = "private-expected-sample"
    plan.write_bytes(runtime.encode(planned))
    flags = ["--text",pointer,"--plan",plan]

    def case(name, value, code, state, options=flags):
        actual.write_bytes(runtime.encode(value) if not isinstance(value,bytes) else value)
        originals = [p.read_bytes() for p in (before, plan, actual)]
        data = run_cli(checker,[before,actual,*options],code)
        ok = data["status"]==state or state in data.get("counts",{})
        result.check(channel+" "+name,ok and data["runtime_verified"] is False and
                     "private-" not in str(data) and originals==[p.read_bytes() for p in (before, plan, actual)])

    case("exact text plan",planned,0,"matches_plan")
    case("field scope only",planned,0,"text_scope_only",flags[:2])
    case("interruption before write",base,1,"not_applied")
    case("empty delta",base,1,"unverified_target",flags[:2])
    wrong = copy.deepcopy(planned)
    target(wrong)["content"][0]["text"]="private-concurrent-edit"
    case("different current wording",wrong,1,"diverged")
    for name, change in [
        ("style",lambda b:b["content"][0].update(styles={})),
        ("id",lambda b:b.pop("id")),
        ("voice",lambda b:b["props"].update(voice=None)),
        ("inline action",lambda b:b["content"].pop()),
        ("localization",lambda b:b["props"]["extra"]["locales"].pop()),
        ("boolean is not one",lambda b:b["props"]["extra"].update(locked=1))]:
        wrong = copy.deepcopy(planned)
        change(target(wrong))
        case("protect "+name,wrong,1,"out_of_scope")
    more = copy.deepcopy(planned)
    more["fragments"][0]["blocks"].append(copy.deepcopy(target(more)))
    case("repeated append",more,1,"diverged",flags[2:])
    altered=copy.deepcopy(planned)
    altered["name"]="private-later-title"
    case("later chapter rename",altered,1,"unplanned",flags[2:])
    case("unchanged array order required",more,1,"out_of_scope")
    case("malformed duplicate key",b'{"x":1,"x":1}',2,"invalid_input")
    case("non-finite",b'{"x":NaN}',2,"invalid_input")
    case("wrong pointer",planned,2,"invalid_input",["--text",prefix+"/id"])
    case("missing intent",planned,2,"invalid_input",[])
    wrong=copy.deepcopy(planned)
    target(wrong)["props"]["voice"]="unapproved.wav"
    plan.write_bytes(runtime.encode(wrong))
    case("plan exceeds text authority",wrong,1,"out_of_scope")
    case("partial write",planned,1,"not_applied",flags[2:])
    p = run_cli(checker,[before,actual,"--plan",plan],1)
    result.check(channel+" keep both outcomes",p["counts"]=={"applied":1,"not_applied":1})


def registry(result):
    area = result.scratch/"area"
    area.mkdir()
    runtime.setup(ROOT, area)
    native(area)
    spec = declaration(area)
    first = spec["versions"]["1.0.0"]["wiki_library"]["items"][0]
    first["documents"][0]["audience"]="creator"
    first["documents"][1]["audience"]="ai"
    packages.register(area,spec,True)
    one=next(i for i in packages.library(area)["items"] if i["id"]=="example.weather" and i["version"]=="1.0.0")
    result.check("registered audiences survive", [d["audience"] for d in one["documents"]]==["creator","ai"])
    area_tool = area/"workbench/workbench_packages.py"
    bad = area/"workbench/packages/plugin-guide/other/state.json"
    bad.parent.mkdir(parents=True)
    bad.write_bytes(b"{}")
    before=runtime.file_map(area)
    keys = ["personal/letsgal-personal","plugin-guide/example.weather@1.0.0","addon/example-reference",
            "plugin-guide/example.weather","plugin-guide/unknown@1.0.0","plugin-guide/example.weather@9.0",
            "plugin-guide/other@1.0"]
    command=["resolve-many","--user-area",area]
    for key in keys:
        command.extend(["--target",key])
    data=run_cli(area_tool,command,1)
    result.check("partial batch",data["status"]=="partial" and
                 [r["status"] for r in data["results"]]==["ready","ready","paused","version-required","unregistered","no-matching-version","error"])
    result.check("metadata only","entry" not in data["results"][2] and "合成" not in str(data) and runtime.file_map(area)==before)
    result.check("independent single lookup",run_cli(area_tool,["resolve","--user-area",area,"--key","plugin-guide/example.weather","--actual-version","1.0.0"])["status"]=="ready")
    result.check("reject escaping batch",packages.resolve_many(area,["plugin-guide/../outside@1.0"])["results"][0]["status"]=="error")
    sample=wiki("example.read","1.0")
    row=sample["items"][0]
    row["documents"][0]["audience"]="shared"
    row["documents"][1]["audience"]="ai"
    result.check("portable audience preserved",mounts.portable_items(sample)[0]["documents"][1]["audience"]=="ai")
    row["documents"][1]["audience"]="bogus"
    try:
        mounts.portable_items(sample)
    except ValueError:
        result.check("reject invalid audience",True)
    else:
        raise AssertionError("invalid audience accepted")
    folder=result.scratch/"source"
    folder.mkdir()
    (folder/"guide.md").write_text("# 人工操作","utf-8")
    (folder/"SKILL.md").write_text("# 编排指令","utf-8")
    manifest={"schema":1,"kind":"plugin","status":"available","id":"example.read","version":"1.0","revision":"a","title":"测试",
              "documents":[{"id":"guide","title":"操作","path":"guide.md","audience":"creator"},
                           {"id":"skill","title":"测试","path":"SKILL.md"}]}
    source=folder/"wiki.json"
    source.write_bytes(runtime.encode(manifest))
    result.check("source role",mounts.read_item(source,"plugin")["documents"][0]["audience"]=="creator")
    result.check("compiled legacy filename",mounts.read_item(source,"plugin",render_html=True)["documents"][1]["audience"]=="ai")

def browser_checks(result, browser_path):
    from playwright.sync_api import sync_playwright, expect
    check=result.check
    payload=wiki("example.author","1.0")
    item=payload["items"][0]
    uid=item["uid"]
    item["documents"]=[
        {"id":"engine","title":"AI 编排指南","html":"<h1>编排规则</h1><p>独立测试指令</p>"},
        {"id":"creator","title":"怎样让 AI 修改台词","html":"<h1>创作步骤</h1><p>读者入口</p>","audience":"creator"},
        {"id":"reference","title":"参数表","html":"<h1>参数表</h1><p>共享测试字段</p>","audience":"shared"},
        {"id":"role","title":"接口细节","html":"<h1>接口细节</h1><p>显式指令零二</p>","audience":"ai"},
        {"id":"helper","title":"如何接入 AI 资料","html":"<h1>安装方法</h1><p>普通教程</p>"},
        {"id":"explicit","title":"AI 操作指令","html":"<h1>看懂操作指令</h1>","audience":"creator"},
        {"id":"legacy","title":"旧版","markdown":"# 旧版规则\n\n文件名推断","path":"SKILL.md"}]
    item["navigation"]={"start":"engine","groups":[{"title":"指南入口","documents":["creator","engine","reference"]}]}
    only=wiki("example.ai","2.0")["items"][0]
    only["documents"]=[{"id":"manual","title":"AI 编排指南","html":"<h1>单独编排</h1><p>仅含编排</p>"}]
    payload["items"].append(only)
    markup,_=render()
    with sync_playwright() as pw:
        options={"headless":True}
        if browser_path:
            options["executable_path"]=str(browser_path)
        browser=pw.chromium.launch(**options)
        page=browser.new_page(viewport={"width":1440,"height":980})
        page.set_default_timeout(4000)
        errors=[]
        sent=[]
        page.on("pageerror",lambda err:errors.append(str(err)))
        page.on("request",lambda r:sent.append(r.url) if r.url.startswith(("https:","http:")) else None)
        page.set_content(markup)
        at=page.locator
        def go(key):
            page.evaluate("key=>location.hash=key",key)
            page.wait_for_timeout(50)
        page.evaluate('Object.defineProperty(navigator,"clipboard",{value:{writeText:async text=>window.COPIED=text},configurable:true})')
        for width in (1440,1280,1024,820,700,390,320):
            page.set_viewport_size({"width":width,"height":900})
            check("desk fits "+str(width),page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
            if width in (1440,390):
                page.screenshot(path=str(result.scratch/("home-"+str(width)+".png")),full_page=True)
        page.set_viewport_size({"width":1280,"height":890})
        check("six tasks",at("#task-tabs button").count()==6)
        for i in range(6):
            at("#task-tab-"+str(i)).click()
            check("task routes "+str(i),page.evaluate("""[...document.querySelectorAll('.task-practice a')].every(a=>!!document.getElementById(decodeURIComponent(a.hash.slice(1))))"""))
        at("#task-tab-5").press("ArrowRight")
        check("keyboard navigation", at("#task-tab-0").get_attribute("aria-selected")=="true")
        at("#request-text").fill("留住伞的颜色")
        at("#request-copy").click()
        copied=page.evaluate("window.COPIED")
        check("advice default", "只根据" in copied and "留住伞的颜色" in copied and "$letsgal-authoring" in copied and "仅允许修改" not in copied)
        at("#request-mode").select_option("edit")
        at("#request-target").fill("  ")
        check("scope required",at("#request-copy").is_disabled())
        at("#request-target").fill("桥边练习章第一句")
        at("#request-preview").click()
        check("capture opt in only",at("#review-mode").input_value()=="none")
        check("explicit no recording","本次不要录制画面或声音" in at("#request-output").inner_text())
        at("#review-mode").select_option("frames")
        check("frames only","不录声音" in at("#request-output").inner_text())
        at("#review-mode").select_option("mix")
        check("scoped av",all(x in at("#request-output").inner_text() for x in ("先听范围内的音频文件","再听实际混音","保持电脑音量和静音状态","不干扰其他应用播放","不能隔离声音时只录画面","不动其他窗口，不录共享声音")) and "本次不要录制" not in at("#request-output").inner_text())
        at("#request-target").fill("另一句")
        check("scope change drops capture",at("#review-mode").input_value()=="none" and "短录" not in at("#request-output").inner_text())
        at("#request-target").fill("桥边练习章第一句")
        check("preview shows scope","桥边练习章第一句" in at("#request-output").inner_text())
        at("#request-copy").click()
        copied=page.evaluate("window.COPIED")
        check("edit boundary", "桥边练习章第一句" in copied and "仅允许修改" in copied and "外部服务" in copied)
        check("exact preview",at("#request-output").text_content()==copied)
        at("#request-text").fill("留住伞的颜色 <i>示例</i>")
        check("safe live preview","<i>示例</i>" in at("#request-output").text_content() and not at("#request-output i").count())
        at("#request-text").fill("留住伞的颜色")
        go("wiki03")
        go("home")
        check("return without inherited permission",at("#request-mode").input_value()=="draft" and at("#request-output").is_hidden())
        at("#request-mode").select_option("edit")
        at("#task-tab-1").click()
        check("task change clears authority",at("#request-mode").input_value()=="draft" and "留住伞" not in at("#request-text").input_value())
        at("#task-tab-0").click()
        check("recover unsent draft",at("#request-text").input_value()=="留住伞的颜色" and at("#request-mode").input_value()=="draft")
        at("#request-reset").click()
        check("reset example", "门旁" in at("#request-text").input_value())
        at("#request-reset").click()
        check("undo reset", at("#request-text").input_value()=="留住伞的颜色")
        at("#request-mode").select_option("inspect")
        page.evaluate('Object.defineProperty(navigator,"clipboard",{value:{writeText:async()=>{throw Error("denied")}},configurable:true})')
        at("#request-copy").click()
        expect(at("#request-fallback")).to_be_visible()
        check("clipboard unavailable", "只读核对" in at("#request-fallback").input_value() and "桥边练习章" not in at("#request-fallback").input_value())
        at("#request-text").fill("  ")
        check("empty request", at("#request-copy").is_disabled() and not at("#request-fallback").input_value())
        at("#task-tab-5").click()
        at("#task-guide").click()
        expect(at("#wiki07")).to_be_visible()
        check("resume opens reader",page.evaluate("decodeURIComponent(location.hash).includes('中断后怎样接着做')"))
        go("home")
        page.evaluate("d=>window.LetsGalWiki.register(d)",payload)
        go("space/legacy%2Fskills%2Fexample.author")
        check("creator start wins",at("#space-start").get_attribute("href")=="#"+uid+"-creator")
        check("guide split",at("#guide-groups .guide-doc").count()==4 and at("#ai-links .ai-doc").count()==3 and not at("#guide-ai").evaluate("el=>el.open"))
        check("manual nav excludes AI",not at('#rail-chapters a[href="#'+uid+'-engine"]').is_visible())
        at("#search").fill("独立测试指令")
        check("AI excluded from default search",at(".search-item").count()==0)
        at("#search-scope").select_option("current-ai")
        check("current AI search",at(".search-item").count()==1)
        at("#search").fill("仅含编排")
        check("other editions excluded",at(".search-item").count()==0)
        at("#search-scope").select_option("ai")
        check("all AI search",at(".search-item").count()==1)
        at("#clear-search").click()
        go(uid+"-engine")
        expect(at("#"+uid+"-engine")).to_be_visible()
        check("old bookmark opens AI",at("#search-scope").input_value()=="current-ai" and at(".rail-ai").evaluate("el=>el.open"))
        check("AI reading stays separate",uid+"-creator" not in at("#reader-nav").inner_html() and uid+"-role" in at("#reader-nav").inner_html())
        go(uid+"-creator")
        check("creator reading stays separate",uid+"-engine" not in at("#reader-nav").inner_html() and uid+"-reference" in at("#reader-nav").inner_html())
        go("space/legacy%2Fskills%2Fexample.ai")
        check("AI only package",at("#ai-only").is_visible() and at("#guide-ai").evaluate("el=>el.open") and not at("#space-start").is_visible())
        go("ai-guides")
        check("AI shelf",at("#ai-catalog .ai-doc").count()==4)
        page.emulate_media(media="print")
        check("AI print",at("article:visible").count()==4 and at('article[data-audience="ai"]:visible').count()==4)
        page.emulate_media(media="screen")
        go("all")
        check("human collection",at('article[data-audience="ai"]:visible').count()==0 and at('article[data-external]:visible').count()==4)
        page.emulate_media(media="print")
        check("human print",at('article[data-audience="ai"]:visible').count()==0 and at('article[data-external]:visible').count()==4)
        page.emulate_media(media="screen")
        legacy=wiki("example.legacy","1.0")
        old=legacy["items"][0]
        old["documents"]=[
            {"id":"guide","title":"怎样写 AI 编排指南","html":"<h1>创作者教程</h1>"},
            {"id":"rules","title":"合成示例","html":"<h2>按任务读取</h2><h2>关键不变量</h2>"},
            {"id":"single","title":"开发教程","html":"<h2>按任务读取</h2>"},
            {"id":"old","title":"合成入口","html":"<p>先读 <code>references/AI-GUIDE.md</code></p>"},
            {"id":"choice","title":"规则索引","audience":"shared","html":"<h2>按任务读取</h2><h2>关键不变量</h2>"}]
        page.evaluate("d=>window.LetsGalWiki.register(d)",legacy)
        go("space/legacy%2Fskills%2Fexample.legacy")
        check("legacy audience by paired headings and explicit index",at("#ai-links a").all_text_contents()==["合成示例","合成入口"])
        check("legacy tutorial and override",at("#guide-groups .guide-doc strong").all_text_contents()==["怎样写 AI 编排指南","开发教程","规则索引"])
        page.evaluate("d=>window.LetsGalWiki.register(d)",payload)
        go("all")
        invalid=copy.deepcopy(payload)
        invalid["items"][0]["documents"][0]["audience"]="other"
        error=page.evaluate("d=>{try{window.LetsGalWiki.register(d);return false}catch(e){return true}}",invalid)
        check("invalid group leaves book intact",error and at("article[data-external]").count()==8)
        for width in (390,1024):
            page.set_viewport_size({"width":width,"height":864})
            for index, key in enumerate(("ai-guides",uid+"-engine","space/legacy%2Fskills%2Fexample.author","wiki07")):
                go(key)
                check(f"reader fits {width}/{index}",page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
        check("offline and error free",not sent and not errors)
        browser.close()

def main():
    arg=argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--scratch",required=True,type=Path)
    arg.add_argument("--browser-path",type=Path)
    arg.add_argument("--contracts-only",action="store_true")
    args=arg.parse_args()
    result=Results(args.scratch)
    for channel in ("stable","beta"):
        edits(result,channel)
    registry(result)
    local_links=destinations(result)
    if not args.contracts_only:
        browser_checks(result,args.browser_path)
    print(json.dumps({"status":"passed","checks":len(result.passed),"browser":not args.contracts_only,"links":local_links,
                      "scope":"isolated edit snapshots, package registry and offline pages"}))


if __name__=="__main__":
    main()
