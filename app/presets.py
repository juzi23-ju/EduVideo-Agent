"""Shared, allowlisted visual presets. No model-generated CSS."""
PRESETS = {
    "classic": ("经典深蓝", "#0f1b2d", "#f2f5f9", "#8fa6bf", "#58c4dd", "#f5b942"),
    "paper": ("方格讲义", "#faf7ee", "#172e46", "#50687d", "#1658aa", "#b33823"),
    "chalk": ("黑板课堂", "#103d35", "#fcfff3", "#b0d7c7", "#89e7d2", "#ffe484"),
    "focus": ("聚焦推导", "#181632", "#f9f7ff", "#bfb6df", "#ae98ff", "#62f4d2"),
}


def palette(name):
    return dict(zip(("label","bg","ink","muted","curve","accent"), PRESETS[name]))


def style(name):
    if name == "classic":
        return ""
    c = palette(name)
    common = """
    body{background:var(--bg);color:var(--ink)}
    .kicker{color:var(--accent)}
    .title-page .subtitle,.note{color:var(--muted)}
    .title-page .rule{background:var(--accent)}
    .step .no{background:transparent;color:var(--muted)}
    .step.current,.conclusion .big{border-color:var(--accent);
      background:color-mix(in srgb,var(--accent) 9%,transparent)}
    .step.current .no{background:var(--accent);color:var(--bg)}
    """
    if name == "paper":
        extra = """
        body{background-image:linear-gradient(#49628f10 1px,transparent 1px),
             linear-gradient(90deg,#49628f10 1px,transparent 1px);background-size:48px 48px}
        .title-page{align-items:flex-start;text-align:left}
        h1{font-family:SimSun,"Microsoft YaHei",serif}
        .kicker{border-left:9px solid var(--accent);padding-left:22px;letter-spacing:3px}
        .title-page .rule{width:100%;height:3px;background:var(--ink)}
        .step,.conclusion .big{border-radius:0;background:#fff9;border-bottom:2px solid #b2c5d4}
        .step.current{border-color:transparent;border-left:8px solid var(--accent);background:#ffe8c8}
        .step .no{border-radius:3px}
        .step.future{opacity:.28}
        """
    elif name == "chalk":
        extra = """
        body{background:radial-gradient(ellipse at 48% 36%,#205c49,var(--bg) 85%)}
        .wrap{box-shadow:inset 0 0 0 12px #805334,inset 0 0 0 18px #cca066}
        h1,.kicker,.title-page .subtitle,.note{font-family:KaiTi,"Microsoft YaHei",sans-serif}
        .title-page .rule{transform:rotate(-2deg);height:5px;width:38%}
        .step,.step.current{background:none;border-color:transparent}
        .step.current .formula{color:var(--accent);border-bottom:3px dashed var(--accent)}
        .step.future{visibility:hidden}
        .conclusion .big{border:4px dashed var(--accent);background:none}
        """
    else:
        extra = """
        body{background:radial-gradient(ellipse at top right,#403267,transparent 68%),var(--bg)}
        .kicker{letter-spacing:10px;font-weight:bold}
        .title-page .rule{height:10px;width:32%;background:linear-gradient(90deg,#ad8bff,#62f4d2)}
        .steps{justify-content:center;flex:1}
        .step:not(.current){display:none}
        .step.current{display:flex;flex-direction:column;gap:42px;border:none;background:none}
        .step.current .formula{font-size:clamp(45px,5vw,92px);max-width:100%}
        .step.current.small .formula{font-size:40px}
        .step.current .no{border-radius:100px;padding:0 28px;width:auto}
        .conclusion .big{background:#302950;border:none;border-left:10px solid var(--accent)}
        """
    return ":root{" + "".join("--"+k+":"+v+";" for k,v in c.items() if k!="label") + "}" + common + extra
