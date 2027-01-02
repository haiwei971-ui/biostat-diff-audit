"""Optional local browser test. Requires Playwright and Chromium. Only bundled synthetic files."""
from pathlib import Path
import secrets
import tempfile

from .packaged import launch,SRC


def main():
    from playwright.sync_api import sync_playwright
    with tempfile.TemporaryDirectory() as root, sync_playwright() as pw:
        with launch(Path(root)/"data") as (api,key):
            browser=pw.chromium.launch()
            page=browser.new_page(viewport={"width":1366,"height":870})
            page.set_default_timeout(15000)
            errors=[]
            page.on("pageerror",lambda error:errors.append(error.name))
            page.goto(api.origin+"/#setup="+key)
            def field(name):
                return page.locator('[name="'+name+'"]')
            def submit(action):
                page.locator('form[data-form="'+action+'"] button[type=submit]').click()
            def nav(key):
                page.locator('nav button[data-key="'+key+'"]').click()
            def check(text):
                page.get_by_text(text,exact=False).first.wait_for(state="visible")
            def fit():
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            password=secrets.token_urlsafe(20)
            field("name").fill("trial_admin")
            for name in ["password","again"]:
                field(name).fill(password)
            submit("setup")
            check("按时收齐率")
            fit()
            def preview(year):
                nav("upload")
                field("label").fill("Oracle test")
                field("cutoff").fill("2025-12-31" if year=="2025" else "2026-01-01")
                field("profile").select_option("oracle")
                for role in ["orders","receipts","invoices"]:
                    field(role).set_input_files(SRC.parent/"examples"/"oracle"/(role+".csv"))
                submit("inspect")
                assert field("year").input_value()==""
                field("year").fill(year)
                field("control").fill("EUR=610")
                page.locator("form[data-form=check] input[type=checkbox]").check()
                submit("check")
                check("03　确认并导入")
            preview("2025")
            submit("commit")
            check("双人复核未完成")
            check("缺少独立总额签认")
            fit()
            nav("overview")
            check("分币种核查进度")
            check("610")
            fit()
            assert page.get_by_text("610",exact=True).count()>=1
            page.set_viewport_size({"width":390,"height":844})
            fit()
            page.locator('button[data-a=jump]').first.click()
            check("批次沿革")
            fit()
            preview("2026")
            check("跨年度单据重叠")
            assert not page.locator("form[data-form=commit]").count()
            fit()
            nav("pilot")
            check("企业验收清单")
            check("命中内置样例文件摘要")
            fit()
            nav("audit")
            check("审计链校验")
            fit()
            assert not errors,errors
            browser.close()
    print("Chromium OK: loopback setup, Oracle CSV mapping, reconciliation, portfolio, cross-year hold, pilot, audit, 1366 and 390 px")


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    try:
        main()
    except Exception as error:
        # Never echo a setup URL, ephemeral credential or session trace in a CI failure.
        import traceback
        line=traceback.extract_tb(error.__traceback__)
        where=[str(x.lineno) for x in line if x.filename==__file__]
        raise SystemExit("Browser rehearsal failed: "+type(error).__name__+" at "+",".join(where)) from None
