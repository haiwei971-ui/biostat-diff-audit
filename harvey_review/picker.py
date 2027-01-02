"""Optional native local file chooser. The command-line path has no Tk dependency."""
from datetime import datetime
import json
from pathlib import Path
import sys
import webbrowser

TITLE = "Harvey BioStat Review"


def choose(dialog, message):
    combined = message.askyesnocancel(TITLE, "One Excel workbook with three sheets?\n"
                                      "Yes · 一个 Excel 工作簿\nNo · 三个独立文件  /  Three separate files")
    if combined is None:
        return
    args = []
    roles = [("workbook", "Excel · 三张表")] if combined else [
        ("orders", "Purchase orders · 采购订单"), ("receipts", "Goods receipts · 收货"),
        ("invoices", "Invoices · 发票")]
    for role, title in roles:
        path = dialog.askopenfilename(title=title)
        if not path:
            return
        args.extend(["--" + role, path])
    if any(Path(path).suffix.lower() in (".csv", ".tsv") for path in args[1::2]):
        comma = message.askyesnocancel(TITLE, "CSV decimal comma? · CSV 是否使用小数逗号？\n"
                                       "Yes · 12,34     No · 12.34")
        if comma is None:
            return
        if comma:
            args.append("--decimal-comma")
    parent = dialog.askdirectory(title="Private output folder · 选择本地私有输出目录", mustexist=True)
    if not parent:
        return
    output = Path(parent) / datetime.now().strftime("BioStat-%Y%m%d-%H%M%S-%f")
    return args + ["--out", str(output)]


def pick(run):
    try:
        from tkinter import Tk, TclError, filedialog, messagebox, simpledialog
    except ImportError:
        print("Tk unavailable. Use --workbook or --orders, --receipts and --invoices.", file=sys.stderr)
        return 2
    try:
        app = Tk()
        app.withdraw()
        try:
            args = choose(filedialog, messagebox)
            if not args:
                print("Import cancelled.", file=sys.stderr)
                return 2
            profile = simpledialog.askstring(TITLE, "Export profile · 导出格式  standard / sap / oracle",
                                             initialvalue="standard")
            if profile is None:
                return 2
            profile = profile.strip().lower()
            if profile not in ("standard", "sap", "oracle"):
                messagebox.showerror(TITLE, "Use standard / sap / oracle")
                return 2
            cutoff = simpledialog.askstring(TITLE, "Cutoff YYYY-MM-DD · 统计截止日，原表无日期时可留空")
            if cutoff is None:
                return 2
            opts = ["--erp", profile] + (["--as-of", cutoff.strip()] if cutoff.strip() else [])
            result, rc = run(opts + args)
            print(json.dumps(result, indent=2))
            if rc == 2:
                messagebox.showerror(TITLE, result.get("message", "Stopped at " + result["stage"]))
            else:
                path = Path(args[-1]).resolve() / "index.html"
                if messagebox.askyesno(TITLE, f"{result['task_count']} review items · 待复核\n{path}\n\n"
                                        "Save the terminal SHA-256 separately.\n"
                                        "Open report? · 单独保留终端摘要，现在打开报告？"):
                    webbrowser.open(path.as_uri())
            return rc
        finally:
            app.destroy()
    except (TclError, OSError, webbrowser.Error):
        print("Desktop unavailable. Use the command line or open the saved report locally.", file=sys.stderr)
        return 2
