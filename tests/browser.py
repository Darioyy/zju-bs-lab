"""浏览器回归测试，只对本机独立演示卷运行。需要 Edge、Playwright 和 Pillow。

在仓库根目录从独立新卷启动部署版 Compose，仅将 nginx 映射到 127.0.0.1:18753。
python tests/browser.py layout rail history custom flow
脚本写入演示账号、模板和新单据，不清库。默认不留截图，可加 --screens。
重建容器保留卷后，按 flow 输出的三笔费用单号运行 python tests/browser.py persist 单号。
"""

from pathlib import Path
import sys
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

BASE = "http://127.0.0.1:18753/"
OUT = Path(".pytest_cache/browser")

errors = []
run = uuid4().hex[:6]


def screen(p, name):
    if "--screens" not in sys.argv:
        return
    OUT.mkdir(parents=True, exist_ok=True)
    p.mouse.move(0, 0)
    p.evaluate("document.fonts.ready")
    p.screenshot(path=OUT / (name + ".png"))


def open_page(p, name):
    p.goto(BASE + name)
    if name not in ("login.html", "register.html"):
        p.wait_for_selector("#rail", state="attached")
    p.evaluate("document.fonts.ready")


def account(user, width=390):
    ctx = browser.new_context(
        locale="zh-CN",
        viewport=dict(width=width, height=844 if width < 850 else 900),
        is_mobile=width < 850,
        has_touch=width < 850,
        reduced_motion="reduce",
    )
    p = ctx.new_page()
    p.set_default_timeout(5000)
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    sign_in(p, user)
    return p


def sign_in(p, user):
    open_page(p, "login.html")
    p.fill("#username", user)
    p.fill("#password", "Demo2026")
    p.click("#login-form button")
    p.wait_for_url("**/index.html")
    p.wait_for_selector("#rail", state="attached")


def fits(p):
    overflow = p.evaluate(
        """() => {
      const els = document.querySelectorAll('html,main,.workspace,.master,.request-view,.timeline,dialog,fieldset,#expense-items,.expense-line,.draft-bar,.relation,.submit-bar,.toolbar,.row,.template-row,.file-row,#report,.query');
      return [...els].filter(e=>e.clientWidth && e.scrollWidth>e.clientWidth+1)
        .map(e=>[e.id||e.className||e.tagName,e.clientWidth,e.scrollWidth]);
    }"""
    )
    assert not overflow, (p.url, p.viewport_size, overflow)


def layout():
    p = account("chenjie", 1440)
    for name in [
        "index.html?q=%232&preview=2",
        "detail.html?id=6",
        "form.html?id=6",
        "form.html",
        "statistics.html",
        "notifications.html",
        "password.html",
        "todo.html",
        "login.html",
        "register.html",
    ]:
        open_page(p, name)
        if name.startswith("index"):
            p.wait_for_selector(".timeline")
        if name.startswith("form"):
            p.wait_for_selector("#request-form:not([inert])")
        for w in (2546, 1440, 1221, 1024, 861, 860, 390, 320):
            p.set_viewport_size(dict(width=w, height=1361 if w > 2000 else 844 if w < 900 else 900))
            p.wait_for_timeout(45)
            fits(p)
            if name.startswith("detail"):
                edit = p.get_by_role("link", name="编辑草稿")
                if w <= 860:
                    assert edit.evaluate(
                        """a=>!a.innerText.trim() && a.clientWidth>=44 && a.clientHeight>=44 &&
                        a.querySelector('svg').getBoundingClientRect().width>=20"""
                    )
                else:
                    expect(edit).to_have_text("编辑草稿")
                    expect(edit.locator("svg")).to_be_hidden()
            if w in (1440, 390) or w == 2546 and name.startswith("index"):
                screen(p, name.split(".")[0] + ("-edit" if "form.html?" in name else "") + str(w))
        print("布局通过", name)
    for file in Path("static").glob("*.html"):
        response = p.request.get(BASE + file.name)
        assert (
            response.ok and 'rel="icon" type="image/svg+xml" sizes="any" href="icon.svg"' in response.text()
        )
    icon = p.request.get(BASE + "icon.svg")
    assert icon.ok and icon.headers["content-type"].startswith("image/svg+xml")
    assert icon.body() == Path("static/icon.svg").read_bytes()
    assert p.evaluate(
        """async()=>{const i=new Image();i.src=document.querySelector('link[rel=icon]').href;
        await i.decode();return i.naturalWidth>0}"""
    )
    print("10 页标签图标和 SVG 解码通过")
    admin = account("admin", 1440)
    open_page(admin, "admin.html")
    admin.click("#template-new")
    for w in [1440, 1024, 861, 390, 320]:
        admin.set_viewport_size(dict(width=w, height=900))
        fits(admin)
    p.context.close()
    admin.context.close()


def fields(p, values):
    for name, value in values.items():
        p.fill(f'[name="{name}"]', value)


def new(p, kind, title):
    open_page(p, "form.html")
    p.wait_for_selector("#request-form:not([inert])")
    p.select_option("#type", kind)
    p.fill("#title", title + run)


def submit(p, status="审批中", save=False):
    p.click("#save-btn" if save else "#submit-btn")
    p.wait_for_selector("#detail .request-title")
    expect(p.locator(".topline .badge")).to_have_text(status)
    fits(p)
    return p.url.split("id=")[-1]


def accept(p, rid, state="审批中", reject=False):
    if "detail.html?id=" + rid not in p.url:
        open_page(p, "detail.html?id=" + rid)
    p.fill("#comment", "请补充凭据" if reject else "已核对，同意。")
    p.once("dialog", lambda d: d.accept())
    p.click("#decision-form .danger" if reject else "#decision-form .primary")
    p.wait_for_selector("#decision-form", state="detached")
    expect(p.locator(".topline .badge")).to_have_text(state)
    fits(p)


def expense_line(p, amount, purpose, category="transport"):
    card = p.locator("#expense-items section:visible")
    card.locator("[data-key=incurred_on]").fill("2026-12-30")
    card.locator("[data-key=category]").select_option(category)
    card.locator("[data-key=amount]").fill(amount)
    card.locator("[data-key=purpose]").fill(purpose)
    return card


def flow():
    from io import BytesIO
    from PIL import Image

    p = account("chenjie")
    m = account("zhangwei")
    f = account("wangfang", 1440)
    e = account("sunming", 1440)
    p.tap("#nav > button")
    p.tap('#rail > a[href="form.html"]')
    p.wait_for_selector("#request-form:not([inert])")
    new(p, "travel", "跨年设备验收")
    fields(
        p,
        {
            "travel.origin": "杭州余杭区未来科技城联合实验室",
            "travel.destination": "上海浦东新区联合研发中心",
            "travel.start_at": "2026-12-30T08:00",
            "travel.end_at": "2027-01-02T16:30",
            "travel.purpose": "现场验收",
            "travel.transport": "高铁",
            "travel.budget": "900.00",
        },
    )
    fits(p)
    travel = submit(p)
    expect(p.locator(".current-step")).to_contain_text("张伟")
    expect(m.locator(".reminder")).to_contain_text(run, timeout=12000)
    m.tap(".reminder a:first-child")
    m.wait_for_selector("#comment")
    accept(m, travel)
    expect(f.locator(".reminder")).to_contain_text(run, timeout=12000)
    f.click(".reminder a:first-child")
    f.wait_for_selector("#comment")
    accept(f, travel, "已通过")
    expect(p.locator(".reminder")).to_contain_text(run, timeout=12000)
    p.tap(".reminder a:first-child")
    expect(p.locator(".topline .badge")).to_have_text("已通过")
    assert p.locator(".timeline .approve").count() == 2
    print("手机差旅、经理审批、财务审批和三个独立会话自动提醒通过")
    new(p, "purchase", "测试设备采购")
    fields(
        p,
        {
            "purchase.arrival_date": "2027-01-07",
            "purchase.reason": "补充测试设备",
            "purchase.budget": "8500",
            "purchase.choice_reason": "报价较低",
            "purchase.items.0.name": "测试主机",
            "purchase.items.0.spec": "基础版",
            "purchase.items.0.quantity": "2",
            "purchase.items.0.unit": "台",
            "purchase.items.0.unit_price": "4100",
        },
    )
    for i in (0, 1):
        fields(
            p,
            {
                f"purchase.quotes.{i}.{k}": v
                for k, v in dict(
                    supplier=["甲公司", "乙公司"][i],
                    quoted_on="2026-12-21",
                    amount=str(8200 + 100 * i),
                    basis="书面报价",
                ).items()
            },
        )
    p.locator("#purchase-quotes [type=radio]").first.check()
    fits(p)
    purchase = submit(p)
    accept(m, purchase)
    accept(f, purchase)
    accept(e, purchase, "已通过")
    open_page(p, "detail.html?id=" + purchase)
    expect(p.locator(".info")).to_contain_text("8,500.00")
    assert p.locator(".info").bounding_box()["y"] < p.locator(".progress").bounding_box()["y"]
    screen(p, "approved-mobile")
    print("手机采购、比价和三级审批通过")
    buf = BytesIO()
    Image.new("RGB", (40, 32), "#" + run).save(buf, format="PNG")
    ticket = dict(name="交通票.png", mimeType="image/png", buffer=buf.getvalue())
    new(p, "expense", "设备验收报销")
    p.select_option("#expense-link", travel)
    p.tap(".relation")
    expect(p.locator("dialog")).to_contain_text("2027-01-02")
    fits(p)
    p.tap("dialog button")
    p.fill("#expense-reason", "交通和现场用餐")
    c = expense_line(p, "100000.01", "高铁往返")
    expect(p.locator("#expense-total")).to_contain_text("待补全")
    c.locator("[data-key=amount]").fill("146.00")
    c.locator("[capture=environment]").set_input_files(ticket)
    p.tap("#add-expense")
    c = expense_line(p, "428", "住宿", "lodging")
    c.locator("input[type=checkbox]").check()
    c.locator("textarea").fill("临时住宿未开票")
    p.tap("#add-expense")
    c = expense_line(p, "68.50", "工作餐", "meal")
    c.locator("input[type=checkbox]").check()
    p.tap("#submit-btn")
    expect(c.locator("textarea")).to_be_focused()
    c.locator("textarea").fill("园区食堂未开票")
    expect(p.locator("#expense-total")).to_contain_text("642.50")
    draft = submit(p, "草稿", True)
    assert not p.locator(".timeline").count()
    expect(p.get_by_role("link", name="编辑草稿")).to_have_text("编辑草稿")
    assert not p.locator(".edit-draft").inner_text().strip()
    p.tap(".edit-draft")
    p.wait_for_selector("#request-form:not([inert])")
    expect(p.locator("#expense-list > button")).to_have_count(3)
    assert not p.locator("#expense-items section:visible").count()
    p.tap(".draft-bar button")
    p.select_option("#expense-link", purchase)
    p.tap(".draft-info .primary")
    p.tap(".relation")
    expect(p.locator("dialog[open]")).to_contain_text("8,500.00")
    p.tap("dialog[open] button")
    p.locator("#expense-list > button").nth(1).tap()
    c.locator("[data-key=amount]").fill("500")
    expect(p.locator("#expense-total")).to_contain_text("714.50")
    fits(p)
    screen(p, "editing-mobile")
    open_page(f, "notifications.html")
    assert submit(p) == draft
    accept(m, draft)
    expect(f.locator("#notices")).to_contain_text("设备验收报销" + run, timeout=12000)
    accept(f, draft, "已通过")
    expect(f.locator(".expense-detail")).to_contain_text("714.50")
    expect(f.locator(".expense-detail")).to_contain_text("园区食堂未开票")
    f.click(".proof summary")
    with f.expect_download() as download:
        f.click(".file-row a[download]")
    assert download.value.path().read_bytes() == buf.getvalue()
    print("三笔费用、拍照选择框、两类关联、保存再编辑、无票校验与下载通过", draft)
    new(p, "expense", "重复票据核对")
    p.fill("#expense-reason", "独立报销")
    c = expense_line(p, "146.00", "交通")
    c.locator(".pickers input").first.set_input_files(ticket)
    warnings = []

    def cancel(d):
        warnings.append(d.message)
        d.dismiss()

    p.once("dialog", cancel)
    p.tap("#submit-btn")
    expect(p.locator("#message")).to_contain_text("重复票据")
    assert "交通票.png" in warnings[0]
    p.once("dialog", lambda d: d.accept())
    duplicate = submit(p)
    open_page(m, "detail.html?id=" + duplicate)
    expect(m.locator(".purchase-alert")).to_contain_text("重复票据")
    accept(m, duplicate, "已驳回", True)
    expect(m.locator(".rejection")).to_contain_text("请补充凭据")
    assert not m.locator(".timeline .future,.timeline .current").count()
    print("跨单重复文件提醒、取消保留、再次提交、审批端预警和驳回通过")
    new(p, "leave", "撤回请假")
    p.fill('[name="leave.reason"]', "个人安排")
    leave = submit(p)
    p.once("dialog", lambda d: d.accept())
    p.get_by_role("button", name="撤回", exact=True).click()
    p.wait_for_selector(".timeline .withdraw")
    assert not p.locator(".timeline .current").count()
    open_page(m, "detail.html?id=" + leave)
    m.wait_for_selector(".timeline .withdraw")
    assert not m.locator("#decision-form").count()
    print("撤回与原待办失效通过")
    open_page(p, "detail.html?id=" + duplicate)
    p.get_by_role("button", name="复制为新草稿").click()
    p.wait_for_selector("#request-form:not([inert])")
    copied = p.url.split("id=")[-1]
    assert copied.isdigit() and copied != duplicate
    p.set_viewport_size(dict(width=1440, height=900))
    open_page(p, "index.html?q=%23" + copied)
    p.locator("#preview").get_by_role("link", name="查看原申请 #" + duplicate, exact=True).click()
    expect(p.locator(".topline .badge")).to_have_text("已驳回")
    assert p.url.endswith("detail.html?id=" + duplicate)
    print("复制被驳回的申请、列表预览追溯原单通过")


def rail():
    """正常动画下切页。只采样固定的品牌区，避开会变色的菜单选项。"""
    from io import BytesIO
    from PIL import Image

    p = account("wangfang", 1440)
    p.emulate_media(reduced_motion="no-preference")
    expect(p.locator("#todo-count")).to_be_visible()
    p.evaluate("document.fonts.ready")
    original = p.query_selector("#rail")
    # 推迟新计数，检查切页是否丢弃仍有效的角标。
    p.evaluate("""() => {
        const fetch = window.fetch;
        const paused = new Promise(resolve => { window.resumeUpdates = resolve; });
        window.fetch = async (...args) => {
            if (args[0] === '/api/notifications/updates') {
                await paused;
            }
            return fetch(...args);
        };
    }""")

    def brand_visible():
        data = p.screenshot(clip=dict(x=12, y=22, width=150, height=48))
        with Image.open(BytesIO(data)) as image:
            return image.convert("L").getextrema()[0] < 140

    assert brand_visible()
    p.click('#rail > a[href="statistics.html"]')
    p.wait_for_url("**/statistics.html")
    frames = [brand_visible() for _ in range(8)]
    assert all(frames), ("切页期间品牌区空白", frames)
    assert original.evaluate("node => node === document.getElementById('rail')")
    assert p.locator("#todo-count").is_visible()
    p.evaluate("resumeUpdates()")
    expect(p.locator("#rail [aria-current=page]")).to_have_attribute("href", "statistics.html")
    p.set_viewport_size(dict(width=390, height=844))
    p.click("#nav > button")
    p.click('#rail > a[href="todo.html"]')
    expect(p.locator("#rail")).to_be_hidden()
    p.set_viewport_size(dict(width=1440, height=900))
    expect(p.locator("#rail")).to_be_visible()
    expect(p.locator("#rail [aria-current=page]")).to_have_attribute("href", "todo.html")
    # 同时覆盖后一页取代前一页的动画，以及网络延迟触发的主动跳过。
    p.evaluate("""() => {
        const fetch = window.fetch;
        window.fetch = async (...args) => {
            if (args[0] === '/api/me') await new Promise(resolve => setTimeout(resolve, 350));
            return fetch(...args);
        };
    }""")
    p.evaluate("navigateTo('statistics.html'); void 0")
    p.wait_for_url("**/statistics.html")
    p.evaluate("navigateTo('password.html')")
    expect(p.locator("#profile")).to_contain_text("王芳")
    assert original.evaluate("node => node === document.getElementById('rail')")
    p.context.close()
    print("侧栏连续显示、角标保留、选中项、手机菜单和慢网连续切页通过")


def history():
    p = account("chenjie", 1440)
    rows = p.locator("#requests > a")
    rows.nth(1).wait_for()
    p.keyboard.press("/")
    expect(p.locator(".search input")).to_be_focused()
    p.keyboard.press("Tab")
    expect(rows.first).to_be_focused()
    p.keyboard.press("ArrowDown")
    expect(rows.nth(1)).to_be_focused()
    one = rows.first.get_attribute("data-id")
    two = rows.nth(1).get_attribute("data-id")
    p.keyboard.press("Enter")
    current = p.locator("#requests > a[aria-current=true]")
    expect(current).to_have_attribute("data-id", two)
    p.go_back()
    expect(current).to_have_attribute("data-id", one)
    p.go_forward()
    expect(current).to_have_attribute("data-id", two)
    p.click(".filter")
    fields(p, {"start": "2026-12-31", "end": "2026-11-30"})
    p.click("#advanced button.primary")
    assert not p.locator("[name=end]").evaluate("e=>e.validity.valid")
    p.keyboard.press("Escape")
    expect(p.locator("[name=end]")).to_have_js_property("validationMessage", "")
    p.click(".filter")
    p.select_option("#status-filter", "draft")
    p.click("#advanced button.primary")
    p.wait_for_url("**/*status=draft*")
    p.fill(".search input", "#6")
    expect(current).to_have_attribute("data-id", "6")
    p.set_viewport_size(dict(width=390, height=844))
    assert rows.first.evaluate(
        """a=>{
        const size=s=>parseFloat(getComputedStyle(a.querySelector(s)).fontSize);
        return size('.subject')>size('.badge') && size('.subject')>size('.meta');
    }"""
    )
    rows.first.click()
    p.click('a[aria-label="返回列表"]')
    expect(current).to_have_attribute("data-id", "6")
    expect(p.locator(".search input")).to_have_value("#6")
    p.set_viewport_size(dict(width=1440, height=900))
    p.wait_for_selector("#preview .edit-draft")
    other = p.context.new_page()
    sign_in(other, "zhangwei")
    expect(p.locator("#rail .account")).to_contain_text("张伟")
    p.wait_for_selector("#empty")
    assert not p.locator(".edit-draft").count()
    other.click("#rail .account button")
    p.wait_for_url("**/login.html*")
    p.context.close()
    print("键盘选单、返回前进、筛选关闭、手机返回、跨标签换号退出通过")


def custom():
    a = account("admin", 1440)
    open_page(a, "admin.html")
    a.click("#template-new")
    name = "用章核准" + run
    a.fill("#template-name", name)
    a.fill("#template-description", "对外用章审批")
    a.select_option("#template-dept", "1")
    for i, v in enumerate(["用章事由", "purpose"]):
        a.locator("#template-fields input").nth(i).fill(v)
    for i, v in enumerate(["部门复核", "印章管理"]):
        a.locator("#template-nodes input").nth(i).fill(v)
    a.locator("#template-nodes select").nth(1).select_option("4")
    a.click("#publish-template")
    expect(a.locator("#template-list")).to_contain_text(name)
    p = account("chenjie")
    open_page(p, "form.html")
    option = p.locator("#type option").filter(has_text=name)
    p.select_option("#type", option.get_attribute("value"))
    p.fill("#title", name)
    p.fill('[name="custom.values.purpose"]', "采购合同")
    rid = submit(p)
    m = account("zhangwei")
    f = account("wangfang")
    accept(m, rid)
    accept(f, rid, "已通过")
    for node in ["部门复核", "印章管理"]:
        expect(f.locator(".timeline")).to_contain_text(node)
    open_page(m, "statistics.html")
    m.wait_for_selector(".department-stats")
    fits(m)
    open_page(p, "register.html")
    fields(
        p,
        dict(
            username="tester" + run, display_name="回归测试", email=run + "@example.org", password="Demo2026"
        ),
    )
    p.select_option("#department_id", "1")
    p.tap("#register-form button")
    expect(p.locator(".subtitle")).to_contain_text("注册申请已提交")
    for page in [a, p, m, f]:
        page.context.close()
    print("发布模板、手机自定义申请和两级审批、部门统计及手机注册通过")


def persist(rid):
    p = account("chenjie")
    open_page(p, "detail.html?id=" + rid)
    expect(p.locator(".topline .badge")).to_have_text("已通过")
    expect(p.locator(".expense-detail")).to_contain_text("714.50")
    expect(p.locator(".timeline .approve")).to_have_count(2)
    p.click(".proof summary")
    with p.expect_download() as download:
        p.click(".file-row a[download]")
    from PIL import Image

    with Image.open(download.value.path()) as img:
        color = bytes(img.getpixel((0, 0))).hex()
    expect(p.locator(".request-title")).to_have_text("设备验收报销" + color)
    p.context.close()
    print("重建后同单金额、状态、历史和票据像素通过", rid)


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            if "layout" in sys.argv:
                layout()
            if "rail" in sys.argv:
                rail()
            if "persist" in sys.argv:
                persist(str(int(sys.argv[sys.argv.index("persist") + 1])))
            if "history" in sys.argv:
                history()
            if "custom" in sys.argv:
                custom()
            if "flow" in sys.argv:
                flow()
        finally:
            if errors:
                print("浏览器报错", errors[:5])
            for ctx in browser.contexts:
                for p in ctx.pages:
                    if sys.exc_info()[0]:
                        print(p.url, p.locator("body").inner_text()[:420])
                        screen(p, "failure" + str(browser.contexts.index(ctx)))
            browser.close()
        assert not errors, errors
