"""Report generation for geo-based AV scans."""

from html import escape
import json
from pathlib import Path
from typing import Dict

from .geo_scan import GeoScanResult, StateResult
from .states import get_state


def generate_html_report(result: GeoScanResult, output_path: Path) -> Path:
    """Generate an HTML report with screenshots for each state."""

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Geo-Based AV Scan Report - {escape(result.url)}</title>
    <style>
        * {{ box-sizing: border-box; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            line-height: 1.6;
            color: #333;
            max-width: 1400px;
            margin: 0 auto;
            padding: 20px;
            background: #f5f5f5;
        }}
        h1 {{ color: #2c3e50; border-bottom: 3px solid #3498db; padding-bottom: 10px; }}
        h2 {{ color: #34495e; margin-top: 30px; }}
        .summary-box {{
            background: white;
            border-radius: 8px;
            padding: 20px;
            margin: 20px 0;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }}
        .summary-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 20px;
            margin: 20px 0;
        }}
        .stat-card {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 20px;
            border-radius: 8px;
            text-align: center;
        }}
        .stat-card.success {{ background: linear-gradient(135deg, #11998e 0%, #38ef7d 100%); }}
        .stat-card.warning {{ background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%); }}
        .stat-card.info {{ background: linear-gradient(135deg, #4facfe 0%, #00f2fe 100%); }}
        .stat-number {{ font-size: 2.5em; font-weight: bold; }}
        .stat-label {{ opacity: 0.9; font-size: 0.9em; }}
        .correlation-table {{
            width: 100%;
            border-collapse: collapse;
            margin: 20px 0;
        }}
        .correlation-table th, .correlation-table td {{
            padding: 12px;
            text-align: left;
            border-bottom: 1px solid #ddd;
        }}
        .correlation-table th {{ background: #34495e; color: white; }}
        .correlation-table tr:hover {{ background: #f5f5f5; }}
        .state-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(350px, 1fr));
            gap: 20px;
            margin: 20px 0;
        }}
        .state-card {{
            background: white;
            border-radius: 8px;
            overflow: hidden;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }}
        .state-card.av-detected {{ border-left: 4px solid #e74c3c; }}
        .state-card.no-av {{ border-left: 4px solid #27ae60; }}
        .state-card.geo-blocked {{ border-left: 4px solid #f39c12; }}
        .state-card.failed {{ border-left: 4px solid #95a5a6; }}
        .state-header {{
            padding: 15px;
            background: #34495e;
            color: white;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }}
        .state-name {{ font-weight: bold; font-size: 1.1em; }}
        .state-law-badge {{
            background: #e74c3c;
            padding: 3px 8px;
            border-radius: 12px;
            font-size: 0.75em;
        }}
        .state-body {{ padding: 15px; }}
        .state-screenshot {{
            width: 100%;
            height: 200px;
            object-fit: cover;
            object-position: top;
            border-bottom: 1px solid #eee;
            cursor: pointer;
        }}
        .state-screenshot:hover {{ opacity: 0.9; }}
        .av-badge {{
            display: inline-block;
            padding: 4px 12px;
            border-radius: 15px;
            font-size: 0.85em;
            font-weight: bold;
            margin: 5px 0;
        }}
        .av-badge.detected {{ background: #fee; color: #c0392b; }}
        .av-badge.not-detected {{ background: #efd; color: #27ae60; }}
        .av-badge.geo-blocked {{ background: #fef3e2; color: #d35400; }}
        .detail-row {{
            display: flex;
            justify-content: space-between;
            padding: 5px 0;
            border-bottom: 1px solid #eee;
        }}
        .detail-label {{ color: #7f8c8d; }}
        .signals-list {{
            font-size: 0.85em;
            margin-top: 10px;
            background: #f9f9f9;
            padding: 8px;
            border-radius: 4px;
        }}
        .signal-item {{
            padding: 4px 0;
            border-bottom: 1px solid #eee;
        }}
        .signal-item:last-child {{
            border-bottom: none;
        }}
        .signal-item small {{
            color: #7f8c8d;
        }}
        .modal {{
            display: none;
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background: rgba(0,0,0,0.9);
            z-index: 1000;
            cursor: pointer;
        }}
        .modal img {{
            max-width: 95%;
            max-height: 95%;
            position: absolute;
            top: 50%;
            left: 50%;
            transform: translate(-50%, -50%);
        }}
        .section-title {{
            display: flex;
            align-items: center;
            gap: 10px;
        }}
        .count-badge {{
            background: #3498db;
            color: white;
            padding: 2px 10px;
            border-radius: 12px;
            font-size: 0.8em;
        }}
    </style>
</head>
<body>
    <h1>Geo-Based Age Verification Scan Report</h1>

    <div class="summary-box">
        <p><strong>URL:</strong> <a href="{escape(result.url)}" target="_blank">{escape(result.url)}</a></p>
        <p><strong>Scan Time:</strong> {result.scan_timestamp}</p>
    </div>

    <div class="summary-grid">
        <div class="stat-card info">
            <div class="stat-number">{result.total_states}</div>
            <div class="stat-label">States Scanned</div>
        </div>
        <div class="stat-card warning">
            <div class="stat-number">{len(result.states_with_av)}</div>
            <div class="stat-label">AV = 1</div>
        </div>
        <div class="stat-card success">
            <div class="stat-number">{len(result.states_without_av)}</div>
            <div class="stat-label">AV = 0</div>
        </div>
    </div>
"""

    av_states = [(code, result.state_results[code]) for code in result.states_with_av]
    if av_states:
        html += f"""
    <h2 class="section-title">
        States WITH Age Verification
        <span class="count-badge">{len(av_states)}</span>
    </h2>
    <div class="state-grid">
"""
        for code, state_result in av_states:
            html += _render_state_card(code, state_result)
        html += "    </div>\n"

    no_av_states = [(code, result.state_results[code]) for code in result.states_without_av]
    if no_av_states:
        html += f"""
    <h2 class="section-title">
        States WITHOUT Age Verification
        <span class="count-badge">{len(no_av_states)}</span>
    </h2>
    <div class="state-grid">
"""
        for code, state_result in no_av_states:
            html += _render_state_card(code, state_result)
        html += "    </div>\n"

    failed_states = [(code, r) for code, r in result.state_results.items() if not r.success]
    if failed_states:
        html += f"""
    <h2 class="section-title">
        Failed Scans
        <span class="count-badge">{len(failed_states)}</span>
    </h2>
    <div class="state-grid">
"""
        for code, state_result in failed_states:
            html += _render_state_card(code, state_result)
        html += "    </div>\n"

    html += """
    <div id="imageModal" class="modal" onclick="this.style.display='none'">
        <img id="modalImage" src="" alt="Screenshot">
    </div>

    <script>
        function showImage(src) {
            document.getElementById('modalImage').src = src;
            document.getElementById('imageModal').style.display = 'block';
        }
    </script>
</body>
</html>
"""

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        f.write(html)

    return output_path


def _render_state_card(code: str, state_result: StateResult) -> str:
    """Render a single state card with signals."""
    state = get_state(code)
    state_name = state.name if state else code

    if not state_result.success:
        card_class = "failed"
    elif state_result.av_detected:
        card_class = "av-detected"
    else:
        card_class = "no-av"

    screenshot_html = ""
    if state_result.screenshot_path:
        screenshot_html = f'''
        <img class="state-screenshot"
             src="{state_result.screenshot_path}"
             alt="{state_name} screenshot"
             onclick="showImage('{state_result.screenshot_path}')"
             onerror="this.style.display='none'">
'''

    if not state_result.success:
        badge = '<span class="av-badge">FAILED</span>'
    elif state_result.av_detected:
        badge = '<span class="av-badge detected">AV = 1</span>'
    else:
        badge = '<span class="av-badge not-detected">AV = 0</span>'

    details_html = ""
    if state_result.success:
        if state_result.av_detected and state_result.signals:
            signal_count = len(state_result.signals)
            signal_types = ", ".join(state_result.signal_types[:3])
            details_html = f'''
            <div class="detail-row">
                <span class="detail-label">Signals</span>
                <span>{signal_count} detected</span>
            </div>
            <div class="detail-row">
                <span class="detail-label">Types</span>
                <span>{signal_types}</span>
            </div>
'''
            details_html += '<div class="signals-list">'
            for signal in state_result.signals[:3]:
                evidence = escape(str(signal.get("evidence", ""))[:50])
                sig_type = escape(str(signal.get("type", "?")))
                sig_name = escape(str(signal.get("name", "?")))
                details_html += f'''
                <div class="signal-item">
                    <strong>[{sig_type}]</strong> {sig_name}
                    <br><small>{evidence}</small>
                </div>'''
            if signal_count > 3:
                details_html += f'<div class="signal-item"><em>+{signal_count - 3} more signals</em></div>'
            details_html += '</div>'
        else:
            details_html = f'''
            <div class="detail-row">
                <span class="detail-label">Page Title</span>
                <span>{escape((state_result.page_title or "N/A")[:40])}</span>
            </div>
'''
    else:
        details_html = f'''
            <div class="detail-row">
                <span class="detail-label">Error</span>
                <span style="color: #e74c3c;">{escape((state_result.error or "Unknown error")[:50])}</span>
            </div>
'''

    return f'''
        <div class="state-card {card_class}">
            {screenshot_html}
            <div class="state-header">
                <span class="state-name">{code} - {state_name}</span>
            </div>
            <div class="state-body">
                {badge}
                {details_html}
            </div>
        </div>
'''


def generate_comparison_csv(result: GeoScanResult, output_path: Path) -> Path:
    """Generate a CSV comparison report with signals."""
    import csv

    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "State Code",
            "State Name",
            "Scan Success",
            "AV Detected (0/1)",
            "Enforcement",
            "Verification Method",
            "Signal Count",
            "Signal Types",
            "Signals (Evidence)",
            "Page Title",
            "Final URL",
            "Screenshot",
            "Scan Time (ms)",
            "Geo-IP Verified",
            "Geo-IP Actual State",
            "Error",
        ])

        for code, state_result in sorted(result.state_results.items()):
            state = get_state(code)

            signal_types = state_result.signal_types
            signals_evidence = "; ".join([
                f"[{s.get('type', '?')}] {s.get('name', '?')}: {s.get('evidence', '')[:40]}"
                for s in state_result.signals[:5]
            ])
            if len(state_result.signals) > 5:
                signals_evidence += f" (+{len(state_result.signals) - 5} more)"

            writer.writerow([
                code,
                state.name if state else "Unknown",
                "Yes" if state_result.success else "No",
                1 if state_result.av_detected else 0,
                state_result.enforcement or "",
                state_result.verification_method or "",
                len(state_result.signals),
                ", ".join(signal_types),
                signals_evidence,
                state_result.page_title or "",
                state_result.final_url or "",
                state_result.screenshot_path or "",
                state_result.scan_time_ms,
                state_result.geo_ip_verified,
                state_result.geo_ip_actual_state or "",
                state_result.error or "",
            ])

    return output_path


def generate_all_reports(result: GeoScanResult, output_dir: Path) -> Dict[str, Path]:
    """Generate all report formats."""
    output_dir.mkdir(parents=True, exist_ok=True)

    reports = {}

    json_path = output_dir / "geo_scan_results.json"
    with open(json_path, "w") as f:
        json.dump(result.to_dict(), f, indent=2)
    reports["json"] = json_path

    html_path = output_dir / "geo_scan_report.html"
    generate_html_report(result, html_path)
    reports["html"] = html_path

    csv_path = output_dir / "geo_scan_comparison.csv"
    generate_comparison_csv(result, csv_path)
    reports["csv"] = csv_path

    return reports
