#!/usr/bin/env python3
"""
Report Formatter for Multi-Agent Stock Analysis Engine
Converts engine JSON into high-impact Hebrew Markdown
"""
import sys
import json

def format_report(data):
    sym = data["symbol"]
    p = data["current_price"]
    tech = data["technical_summary"]
    agents = data["agent_reports"]
    master = data["master_decision"]
    
    lines = []
    lines.append(f"# 📊 דוח אנליזה מרובת-סוכנים עבור מניית {sym}")
    lines.append(f"**מחיר נוכחי:** ${p:.2f} | **תאריך עדכון:** {data['timestamp']}")
    lines.append("")
    
    # Overview metrics table
    lines.append("### 📌 מדדי מפתח מרכזיים:")
    lines.append("| מדד | ערך | משמעות |")
    lines.append("| :--- | :--- | :--- |")
    lines.append(f"| **SMA 150 (עוגן מוסדי - מיכוש)** | ${tech['sma_150']:.2f} | מרחק מהממוצע: +{tech['dist_from_sma_150_pct']:.1f}% |")
    lines.append(f"| **SMA 50 / 200** | ${tech['sma_50']:.2f} / ${tech['sma_200']:.2f} | שיפוע 200 ימים: +{tech['sma_200_slope_pct']:.2f}% |")
    lines.append(f"| **10 EMA / 20 EMA (קולמאגי)** | ${tech['ema_10']:.2f} / ${tech['ema_20']:.2f} | מומנטום קצר טווח |")
    lines.append(f"| **RVOL (נפח יחסי לפריצה)** | {tech['rvol']:.2f}x | רף מוסדי נדרש: >1.5x |")
    lines.append(f"| **תנודתיות יומית (ATR 14)** | ${tech['atr_14']:.2f} | {tech['atr_14']/p*100:.1f}% תנועה יומית |")
    lines.append(f"| **שיא 52 שבועות** | ${tech['high_52w']:.2f} | מרחק מהשיא: -{tech['pct_below_52w_high']:.1f}% |")
    lines.append(f"| **עוצמה יחסית (RS vs SPY)** | +{tech['rs_excess_3m']:.1f}% | מומנטום 3 חודשים עודף |")
    lines.append("")
    
    # Part 1: Specialist Agents Findings
    lines.append("---")
    lines.append("## 🔍 1. ממצאי הסוכנים המומחים (Specialist Agents)")
    lines.append("")
    
    for ag in agents:
        rec_badge = "🟢" if "BULLISH" in ag["recommendation"] else ("🟡" if "NEUTRAL" in ag["recommendation"] else "🔴")
        lines.append(f"### {rec_badge} {ag['agent']}")
        lines.append(f"* **ציון סוכן:** `{ag['score']}` | **המלצה:** **{ag['recommendation']}**")
        lines.append(f"* **שורה תחתונה:** {ag['summary']}")
        lines.append("* **נקודות מרכזיות:**")
        for f in ag["key_findings"]:
            lines.append(f"  * {f}")
        lines.append("")
        
    # Part 2: Master Arbiter Synthesis
    lines.append("---")
    lines.append("## ⚖️ 2. פסיקת סוכן-העל (Master Arbiter Consensus)")
    lines.append("")
    lines.append(f"### {master['status_color']} החלטה אופרטיבית: **{master['action']}**")
    lines.append(f"* **קונצנזוס סוכנים:** `{master['agent_consensus']}`")
    lines.append(f"* **ציון משוקלל כולל:** `{master['composite_score']}`")
    lines.append("")
    
    # Part 3: Operational Trade Plan
    lines.append("### 🎯 תוכנית מסחר מדויקת (Trade Plan):")
    lines.append("| פרמטר מסחר | רמת מחיר | אחוז מהכניסה / זמן משוער |")
    lines.append("| :--- | :--- | :--- |")
    lines.append(f"| **מחיר כניסה מומלץ (Entry Trigger)** | **${master['entry_price']:.2f}** | נקודת פריצה / מחיר נוכחי |")
    lines.append(f"| **סטופ לוס קשיח (Hard Stop Loss)** | **${master['stop_loss']:.2f}** | **-{master['risk_pct']:.1f}% סיכון לחשבון** |")
    lines.append(f"| **יעד רווח 1 (TP1 - מימוש 1/3 והעברה ל-BE)** | **${master['take_profit_1']:.2f}** | +{((master['take_profit_1']/master['entry_price'])-1)*100:.1f}% (צפי: ~{master['days_tp1']} ימי מסחר) |")
    lines.append(f"| **יעד רווח 2 (TP2 - יעד בולקובסקי מדוד)** | **${master['take_profit_2']:.2f}** | +{((master['take_profit_2']/master['entry_price'])-1)*100:.1f}% (צפי: ~{master['days_tp2']} ימי מסחר) |")
    lines.append(f"| **יעד רווח 3 (TP3 - רץ מומנטום מלא)** | **${master['take_profit_3']:.2f}** | +{((master['take_profit_3']/master['entry_price'])-1)*100:.1f}% (רכיבה על 10/20 EMA) |")
    lines.append("")
    
    lines.append("### 🚪 נקודות יציאה אלטרנטיביות מחוץ לסטופ (Alternative Exit Signals):")
    for exit_rule in master["alternative_exits"]:
        lines.append(f"* ⚠️ {exit_rule}")
        
    return "\n".join(lines)

if __name__ == "__main__":
    raw = sys.stdin.read()
    if raw.strip():
        data = json.loads(raw)
        print(format_report(data))
