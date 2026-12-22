import os
import sys
import json
import threading
import datetime
from pathlib import Path

# Bảo vệ an toàn trong môi trường Windows EXE (tránh NoneType write crash)
if sys.stdout is None:
    sys.stdout = open(os.devnull, 'w', encoding='utf-8')
if sys.stderr is None:
    sys.stderr = open(os.devnull, 'w', encoding='utf-8')

import webview

# Thêm thư mục hiện tại vào sys.path
if getattr(sys, 'frozen', False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent

if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import config
from database import (
    init_db,
    get_stats,
    get_top_opportunities,
    get_all_topics,
    delete_session,
    rename_topic,
    export_to_csv,
    get_connection,
    get_research_topics,
    get_research_topic_by_id,
    create_research_topic,
    update_research_topic,
    delete_research_topic
)
from scrapers.seed_generator import harvest_all_raw_keywords
from pipeline.filter_engine import run_pre_filtering
from pipeline.gemini_analyzer import run_gemini_analysis_batch
from pipeline.deep_search_engine import run_deep_keyword_pipeline

# Logger thread-safe lưu trữ log trong bộ nhớ để giao diện polling
class AppLogger:
    def __init__(self):
        self.logs = []
        self._lock = threading.Lock()

    def log(self, msg):
        with self._lock:
            self.logs.append(str(msg))

    def pop_all(self):
        with self._lock:
            if not self.logs:
                return []
            res = list(self.logs)
            self.logs.clear()
            return res

app_logger = AppLogger()

APP_HTML = r"""<!DOCTYPE html>
<html lang="vi" data-theme="dark">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Scraping Tool Keyword - Pro</title>
    <style>
        /* CSS Variables - DARK THEME (Mặc định) */
        :root[data-theme="dark"] {
            --bg-body: #0a0e17;
            --bg-navbar: rgba(13, 19, 31, 0.95);
            --bg-card: rgba(20, 27, 44, 0.7);
            --bg-card-hover: rgba(28, 38, 60, 0.9);
            --bg-input: rgba(10, 14, 23, 0.85);
            --bg-console: #070a10;
            --bg-console-header: rgba(255, 255, 255, 0.03);
            --bg-log-row: rgba(255, 255, 255, 0.03);
            --bg-log-row-hover: rgba(255, 255, 255, 0.06);
            --text-console: #cbd5e1;
            --border: rgba(255, 255, 255, 0.08);
            --border-hover: rgba(16, 185, 129, 0.4);
            --text-main: #f1f5f9;
            --text-muted: #94a3b8;
            --text-dim: #64748b;
            --shadow-card: 0 4px 20px rgba(0, 0, 0, 0.3);
            --tag-bg: rgba(255, 255, 255, 0.05);
        }

        /* CSS Variables - LIGHT THEME (Giao diện Sáng cao cấp & rõ nét) */
        :root[data-theme="light"] {
            --bg-body: #f1f5f9;
            --bg-navbar: #ffffff;
            --bg-card: #ffffff;
            --bg-card-hover: #f8fafc;
            --bg-input: #f8fafc;
            --bg-console: #ffffff;
            --bg-console-header: #f8fafc;
            --bg-log-row: #ffffff;
            --bg-log-row-hover: #f1f5f9;
            --text-console: #0f172a;
            --border: #cbd5e1;
            --border-hover: #10b981;
            --text-main: #0f172a;
            --text-muted: #334155;
            --text-dim: #64748b;
            --shadow-card: 0 4px 14px rgba(0, 0, 0, 0.05);
            --tag-bg: #e2e8f0;
        }

        :root {
            --primary: #10b981;
            --primary-hover: #059669;
            --primary-glow: rgba(16, 185, 129, 0.25);
            --accent-blue: #38bdf8;
            --accent-gold: #f59e0b;
            --accent-purple: #a855f7;
            --danger: #ef4444;
        }

        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
            transition: background-color 0.2s ease, border-color 0.2s ease, color 0.2s ease;
        }

        body {
            background-color: var(--bg-body);
            color: var(--text-main);
            height: 100vh;
            display: flex;
            flex-direction: column;
            overflow: hidden;
            user-select: none;
        }

        /* Top Navbar */
        .navbar {
            height: 68px;
            background: var(--bg-navbar);
            backdrop-filter: blur(20px);
            border-bottom: 1px solid var(--border);
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 0 28px;
            z-index: 100;
        }

        .brand-box {
            display: flex;
            align-items: center;
            gap: 12px;
        }

        .brand-icon {
            width: 40px;
            height: 40px;
            background: linear-gradient(135deg, #10b981, #047857);
            border-radius: 12px;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 20px;
            box-shadow: 0 0 16px var(--primary-glow);
        }

        .brand-title {
            font-size: 16px;
            font-weight: 800;
            letter-spacing: 0.5px;
            display: flex;
            align-items: center;
            gap: 8px;
        }

        .model-badge {
            font-size: 10px;
            padding: 2px 7px;
            border-radius: 6px;
            background: linear-gradient(135deg, #8b5cf6, #6366f1);
            color: #ffffff;
            font-weight: 700;
            letter-spacing: 0.3px;
        }

        .brand-subtitle {
            font-size: 11px;
            color: var(--text-muted);
            font-weight: 500;
        }

        .nav-tabs {
            display: flex;
            gap: 8px;
            background: var(--bg-card);
            padding: 5px;
            border-radius: 12px;
            border: 1px solid var(--border);
        }

        .nav-btn {
            background: transparent;
            border: none;
            padding: 8px 18px;
            border-radius: 8px;
            color: var(--text-muted);
            font-size: 13px;
            font-weight: 600;
            cursor: pointer;
            display: flex;
            align-items: center;
            gap: 8px;
            transition: all 0.15s ease;
        }

        .nav-btn:hover {
            color: var(--text-main);
        }

        .nav-btn.active {
            background: var(--primary);
            color: #ffffff;
            box-shadow: 0 2px 10px var(--primary-glow);
        }

        .nav-right {
            display: flex;
            align-items: center;
            gap: 14px;
        }

        .theme-btn {
            background: var(--bg-card);
            border: 1px solid var(--border);
            color: var(--text-muted);
            padding: 7px 12px;
            border-radius: 20px;
            font-size: 12px;
            font-weight: 600;
            cursor: pointer;
            display: flex;
            align-items: center;
            gap: 6px;
        }

        .theme-btn:hover {
            color: var(--text-main);
            border-color: var(--border-hover);
        }

        .nav-status {
            display: flex;
            align-items: center;
            gap: 8px;
            font-size: 12px;
            color: var(--primary);
            background: rgba(16, 185, 129, 0.1);
            padding: 6px 14px;
            border-radius: 20px;
            border: 1px solid rgba(16, 185, 129, 0.25);
            font-weight: 600;
        }

        .nav-status.dry {
            color: var(--accent-gold);
            background: rgba(245, 158, 11, 0.1);
            border-color: rgba(245, 158, 11, 0.25);
        }

        .status-dot {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: currentColor;
            box-shadow: 0 0 8px currentColor;
        }

        /* Main View Container */
        .content-area {
            flex: 1;
            overflow-y: auto;
            position: relative;
        }

        .tab-pane {
            display: none;
            padding: 20px 28px;
            height: 100%;
        }

        .tab-pane.active {
            display: block;
        }

        /* Metric Cards */
        .metrics-grid {
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 16px;
            margin-bottom: 16px;
        }

        .metric-card {
            background: var(--bg-card);
            border: 1px solid var(--border);
            border-radius: 14px;
            padding: 16px 20px;
            display: flex;
            flex-direction: column;
            gap: 6px;
            box-shadow: var(--shadow-card);
            position: relative;
            overflow: hidden;
        }

        .metric-card:hover {
            transform: translateY(-2px);
            border-color: var(--border-hover);
        }

        .metric-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
        }

        .metric-label {
            font-size: 11px;
            color: var(--text-muted);
            text-transform: uppercase;
            font-weight: 700;
            letter-spacing: 0.6px;
        }

        .metric-icon {
            font-size: 15px;
            opacity: 0.8;
        }

        .metric-value {
            font-size: 26px;
            font-weight: 800;
            letter-spacing: -0.5px;
        }

        .metric-card.gold .metric-value { color: var(--accent-gold); }
        .metric-card.green .metric-value { color: var(--primary); }
        .metric-card.blue .metric-value { color: var(--accent-blue); }

        /* Prompt Panel (AI Custom Semantic Prompt) */
        .prompt-panel {
            background: var(--bg-card);
            border: 1px solid var(--border);
            border-radius: 14px;
            padding: 14px 18px;
            margin-bottom: 14px;
            box-shadow: var(--shadow-card);
            display: flex;
            flex-direction: column;
            gap: 8px;
        }

        .prompt-panel:focus-within {
            border-color: rgba(16, 185, 129, 0.5);
            box-shadow: 0 4px 16px rgba(16, 185, 129, 0.1);
        }

        .prompt-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
        }

        .prompt-title {
            display: flex;
            align-items: center;
            gap: 8px;
            font-size: 12px;
            font-weight: 700;
            color: var(--text-main);
        }

        .prompt-badge {
            font-size: 10px;
            font-weight: 700;
            text-transform: uppercase;
            padding: 2px 7px;
            border-radius: 6px;
            background: rgba(168, 85, 247, 0.15);
            color: var(--accent-purple);
            border: 1px solid rgba(168, 85, 247, 0.3);
            letter-spacing: 0.5px;
        }

        .preset-clear-btn {
            background: transparent;
            border: none;
            color: var(--text-muted);
            font-size: 11px;
            font-weight: 600;
            cursor: pointer;
            padding: 3px 8px;
            border-radius: 6px;
        }

        .preset-clear-btn:hover {
            color: var(--danger);
            background: rgba(239, 68, 68, 0.1);
        }

        .prompt-textarea {
            width: 100%;
            padding: 10px 14px;
            background: var(--bg-input);
            border: 1px solid var(--border);
            border-radius: 8px;
            color: var(--text-main);
            font-size: 13px;
            font-family: inherit;
            line-height: 1.45;
            resize: vertical;
            min-height: 52px;
            outline: none;
        }

        .prompt-textarea:focus {
            border-color: var(--primary);
        }

        .prompt-presets {
            display: flex;
            align-items: center;
            flex-wrap: wrap;
            gap: 6px;
        }

        .preset-label {
            font-size: 11px;
            font-weight: 600;
            color: var(--text-dim);
            text-transform: uppercase;
            letter-spacing: 0.5px;
        }

        .preset-pill {
            padding: 3px 9px;
            border-radius: 16px;
            border: 1px solid var(--border);
            background: var(--tag-bg);
            color: var(--text-muted);
            font-size: 11px;
            font-weight: 500;
            cursor: pointer;
            display: inline-flex;
            align-items: center;
            gap: 4px;
        }

        .preset-pill:hover {
            color: var(--text-main);
            border-color: var(--primary);
            background: rgba(16, 185, 129, 0.1);
            transform: translateY(-1px);
        }

        .quick-pill {
            padding: 4px 11px;
            border-radius: 16px;
            border: 1px solid var(--border);
            background: var(--bg-card);
            color: var(--text-main);
            font-size: 11.5px;
            font-weight: 600;
            cursor: pointer;
            display: inline-flex;
            align-items: center;
            gap: 4px;
            transition: all 0.2s ease;
        }

        .quick-pill:hover {
            border-color: var(--accent-blue);
            color: var(--accent-blue);
            background: var(--bg-card-hover);
            transform: translateY(-1px);
        }

        .rename-topic-btn:hover {
            border-color: var(--accent-blue) !important;
            color: var(--accent-blue) !important;
            background: rgba(56, 189, 248, 0.1) !important;
        }

        /* Control Panel */
        .control-panel {
            background: var(--bg-card);
            border: 1px solid var(--border);
            border-radius: 14px;
            padding: 14px 20px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 20px;
            margin-bottom: 14px;
            box-shadow: var(--shadow-card);
        }

        .control-group {
            display: flex;
            align-items: center;
            gap: 24px;
            flex: 1;
        }

        .slider-box {
            display: flex;
            flex-direction: column;
            gap: 6px;
            flex: 1;
        }

        .slider-header {
            display: flex;
            justify-content: space-between;
            font-size: 12px;
            color: var(--text-muted);
        }

        .slider-header b {
            color: var(--text-main);
            font-weight: 700;
        }

        input[type="range"] {
            -webkit-appearance: none;
            width: 100%;
            height: 6px;
            border-radius: 4px;
            background: var(--border);
            outline: none;
        }

        input[type="range"]::-webkit-slider-thumb {
            -webkit-appearance: none;
            width: 16px;
            height: 16px;
            border-radius: 50%;
            background: var(--primary);
            cursor: pointer;
            box-shadow: 0 0 8px var(--primary);
        }

        .btn-group {
            display: flex;
            gap: 10px;
        }

        .btn {
            padding: 9px 18px;
            border-radius: 10px;
            border: none;
            font-size: 13px;
            font-weight: 700;
            cursor: pointer;
            display: flex;
            align-items: center;
            gap: 6px;
            transition: all 0.15s ease;
        }

        .btn-primary {
            background: linear-gradient(135deg, #10b981, #059669);
            color: #ffffff;
            box-shadow: 0 3px 12px var(--primary-glow);
        }

        .btn-primary:hover {
            background: linear-gradient(135deg, #059669, #047857);
            transform: translateY(-1px);
        }

        .btn-secondary {
            background: var(--tag-bg);
            color: var(--text-main);
            border: 1px solid var(--border);
        }

        .btn-secondary:hover {
            border-color: var(--border-hover);
        }

        .btn:disabled {
            opacity: 0.5;
            cursor: not-allowed;
            transform: none !important;
        }

        /* Log Console (Rich HTML Activity Feed) */
        .console-container {
            background: var(--bg-console);
            border: 1px solid var(--border);
            border-radius: 14px;
            display: flex;
            flex-direction: column;
            height: calc(100vh - 460px);
            min-height: 230px;
            overflow: hidden;
            box-shadow: var(--shadow-card);
        }

        .console-header {
            padding: 10px 18px;
            background: var(--bg-console-header);
            border-bottom: 1px solid var(--border);
            display: flex;
            align-items: center;
            justify-content: space-between;
            font-size: 12px;
            font-weight: 700;
            color: var(--text-muted);
        }

        .console-body {
            flex: 1;
            padding: 12px 16px;
            overflow-y: auto;
            font-family: 'JetBrains Mono', -apple-system, monospace;
            font-size: 12px;
            line-height: 1.5;
            color: var(--text-console);
            display: flex;
            flex-direction: column;
            gap: 5px;
            user-select: text;
        }

        /* Structured HTML Log Components */
        .log-phase-banner {
            display: flex;
            align-items: center;
            gap: 10px;
            padding: 8px 12px;
            border-radius: 8px;
            margin: 6px 0 2px 0;
            font-weight: 700;
        }

        .log-phase-banner.t1 {
            background: rgba(56, 189, 248, 0.12);
            border-left: 4px solid var(--accent-blue);
            color: #e0f2fe;
        }

        .log-phase-banner.t2 {
            background: rgba(168, 85, 247, 0.12);
            border-left: 4px solid var(--accent-purple);
            color: #f3e8ff;
        }

        .log-phase-banner.t3 {
            background: rgba(16, 185, 129, 0.12);
            border-left: 4px solid var(--primary);
            color: #d1fae5;
        }

        .log-phase-banner.done {
            background: linear-gradient(90deg, rgba(16, 185, 129, 0.2), rgba(245, 158, 11, 0.15));
            border-left: 4px solid var(--accent-gold);
            color: #fef3c7;
        }

        .phase-tag {
            font-size: 10px;
            font-weight: 800;
            text-transform: uppercase;
            padding: 2px 6px;
            border-radius: 5px;
            background: rgba(255, 255, 255, 0.15);
            letter-spacing: 0.5px;
        }

        .phase-title {
            font-size: 12px;
            letter-spacing: 0.3px;
        }

        .log-prompt-box {
            background: rgba(245, 158, 11, 0.08);
            border: 1px dashed rgba(245, 158, 11, 0.4);
            border-radius: 8px;
            padding: 7px 12px;
            display: flex;
            align-items: center;
            gap: 8px;
            font-size: 12px;
            color: var(--accent-gold);
            margin: 2px 0;
        }

        .log-opp-row {
            background: var(--bg-log-row);
            border: 1px solid var(--border);
            border-radius: 8px;
            padding: 6px 12px;
            display: flex;
            align-items: center;
            gap: 10px;
            font-size: 12px;
            color: var(--text-main);
            transition: all 0.15s ease;
        }

        .log-opp-row:hover {
            background: var(--bg-log-row-hover);
            border-color: var(--border-hover);
        }

        /* Light Theme Overrides cho Activity Feed Console */
        :root[data-theme="light"] .console-container {
            background: #ffffff;
            box-shadow: 0 4px 20px rgba(0, 0, 0, 0.06);
        }
        :root[data-theme="light"] .console-header {
            background: #f8fafc;
            border-bottom: 1px solid #cbd5e1;
            color: #334155;
        }
        :root[data-theme="light"] .console-body {
            background: #ffffff;
            color: #0f172a;
        }
        :root[data-theme="light"] .log-opp-row {
            background: #f8fafc;
            border: 1px solid #e2e8f0;
            color: #0f172a;
        }
        :root[data-theme="light"] .log-opp-row:hover {
            background: #f1f5f9;
            border-color: #10b981;
        }
        :root[data-theme="light"] .log-kw {
            color: #0284c7;
            font-weight: 600;
        }
        :root[data-theme="light"] .log-entity {
            color: #0f172a;
        }
        :root[data-theme="light"] .log-phase-banner.t1 {
            background: #e0f2fe;
            border-left: 4px solid #0284c7;
            color: #0369a1;
        }
        :root[data-theme="light"] .log-phase-banner.t2 {
            background: #f3e8ff;
            border-left: 4px solid #9333ea;
            color: #6b21a8;
        }
        :root[data-theme="light"] .log-phase-banner.t3 {
            background: #ecfdf5;
            border-left: 4px solid #10b981;
            color: #047857;
        }
        :root[data-theme="light"] .log-phase-banner.done {
            background: #fef3c7;
            border-left: 4px solid #f59e0b;
            color: #92400e;
        }
        :root[data-theme="light"] .log-switch-card {
            background: #f0fdf4;
            border: 1px solid #10b981;
            color: #0f172a;
        }
        :root[data-theme="light"] .phase-tag {
            background: rgba(0, 0, 0, 0.08);
            color: inherit;
        }
        :root[data-theme="light"] .log-score.dim {
            background: #f1f5f9;
            color: #64748b;
            border: 1px solid #cbd5e1;
        }
        :root[data-theme="light"] .log-score.green {
            background: rgba(16, 185, 129, 0.15) !important;
            color: #059669 !important;
            border: 1px solid #10b981 !important;
        }
        :root[data-theme="light"] .log-score.orange {
            background: rgba(245, 158, 11, 0.15) !important;
            color: #d97706 !important;
            border: 1px solid #f59e0b !important;
        }
        :root[data-theme="light"] .log-score.red {
            background: rgba(239, 68, 68, 0.15) !important;
            color: #dc2626 !important;
            border: 1px solid #ef4444 !important;
        }

        .log-idx {
            font-size: 11px;
            color: var(--text-dim);
            font-weight: 600;
            min-width: 42px;
        }

        .log-kw {
            color: var(--accent-blue);
            font-style: italic;
            font-weight: 500;
        }

        .log-score {
            padding: 2px 8px;
            border-radius: 12px;
            font-size: 11px;
            font-weight: 700;
            white-space: nowrap;
        }

        .log-score.green {
            background: rgba(16, 185, 129, 0.2) !important;
            color: #10b981 !important;
            border: 1px solid rgba(16, 185, 129, 0.5) !important;
        }

        .log-score.orange, .log-score.gold {
            background: rgba(245, 158, 11, 0.2) !important;
            color: #f59e0b !important;
            border: 1px solid rgba(245, 158, 11, 0.5) !important;
        }

        .log-score.red {
            background: rgba(239, 68, 68, 0.2) !important;
            color: #ef4444 !important;
            border: 1px solid rgba(239, 68, 68, 0.5) !important;
        }

        .log-score.dim {
            background: rgba(255, 255, 255, 0.05);
            color: var(--text-dim);
            border: 1px solid var(--border);
        }

        .log-sell-tag {
            font-size: 10px;
            font-weight: 700;
            padding: 2px 6px;
            border-radius: 4px;
            white-space: nowrap;
        }

        .log-sell-tag.sell-yes {
            background: rgba(16, 185, 129, 0.15);
            color: var(--primary);
        }

        .log-sell-tag.sell-no {
            background: rgba(239, 68, 68, 0.15);
            color: var(--danger);
        }

        .log-entity {
            color: var(--text-main);
            font-weight: 600;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
            max-width: 320px;
        }

        .log-seed-row {
            display: flex;
            align-items: center;
            gap: 8px;
            padding: 2px 4px;
            font-size: 11px;
            color: var(--text-muted);
        }

        .seed-idx { color: var(--text-dim); }
        .seed-text { color: var(--text-main); font-weight: 500; }
        .seed-badge {
            background: rgba(56, 189, 248, 0.12);
            color: var(--accent-blue);
            padding: 1px 6px;
            border-radius: 4px;
            font-size: 10px;
        }

        .log-line {
            display: flex;
            gap: 8px;
            padding: 2px 4px;
            color: var(--text-muted);
            font-size: 11.5px;
        }

        .log-time {
            color: var(--text-dim);
            font-size: 10px;
            min-width: 48px;
        }

        .log-switch-card {
            background: linear-gradient(135deg, rgba(16, 185, 129, 0.15), rgba(56, 189, 248, 0.15));
            border: 1px solid var(--primary);
            border-radius: 10px;
            padding: 12px 16px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            margin: 6px 0;
            color: var(--text-main);
        }

        /* Opportunities View & Topic Filter */
        .filter-row {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 16px;
            margin-bottom: 18px;
            background: var(--bg-card);
            border: 1px solid var(--border);
            padding: 12px 18px;
            border-radius: 14px;
            box-shadow: var(--shadow-card);
            flex-wrap: wrap;
        }

        .filter-group-left {
            display: flex;
            align-items: center;
            gap: 12px;
            flex: 1 1 520px;
            flex-wrap: wrap;
        }

        .topic-filter-box {
            display: flex;
            align-items: center;
            gap: 8px;
        }

        .topic-label {
            font-size: 12px;
            font-weight: 700;
            color: var(--text-muted);
            white-space: nowrap;
        }

        .topic-dropdown {
            padding: 8px 12px;
            background: var(--bg-input);
            border: 1px solid var(--border);
            border-radius: 8px;
            color: var(--text-main);
            font-size: 12.5px;
            font-weight: 600;
            outline: none;
            min-width: 190px;
            max-width: 260px;
            cursor: pointer;
        }

        .topic-dropdown:focus {
            border-color: var(--primary);
        }

        .search-input {
            flex: 1 1 200px;
            min-width: 200px;
            padding: 8px 14px;
            background: var(--bg-input);
            border: 1px solid var(--border);
            border-radius: 8px;
            color: var(--text-main);
            font-size: 13px;
            outline: none;
        }

        .search-input:focus {
            border-color: var(--primary);
        }

        .score-filter-box {
            display: flex;
            align-items: center;
            gap: 8px;
            padding: 6px 12px;
            background: var(--bg-input);
            border: 1px solid var(--border);
            border-radius: 8px;
            white-space: nowrap;
            flex-shrink: 0;
        }

        .filter-group-right {
            display: flex;
            align-items: center;
            gap: 8px;
            flex-wrap: wrap;
        }

        .delete-topic-btn {
            color: var(--danger) !important;
            border-color: rgba(239, 68, 68, 0.3) !important;
        }

        .delete-topic-btn:hover {
            background: rgba(239, 68, 68, 0.1) !important;
            border-color: var(--danger) !important;
        }

        .cards-list {
            display: flex;
            flex-direction: column;
            gap: 12px;
            max-height: calc(100vh - 195px);
            overflow-y: auto;
            padding-right: 4px;
        }

        .opp-card {
            background: var(--bg-card);
            border: 1px solid var(--border);
            border-radius: 12px;
            padding: 16px 20px;
            display: flex;
            flex-direction: column;
            gap: 8px;
            box-shadow: var(--shadow-card);
            transition: all 0.2s ease;
        }

        .opp-card:hover {
            border-color: var(--border-hover);
            transform: translateX(2px);
        }

        .opp-card-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
        }

        .opp-title-box {
            display: flex;
            align-items: center;
            gap: 10px;
        }

        .badge-score {
            font-size: 11.5px;
            font-weight: 800;
            padding: 3px 9px;
            border-radius: 16px;
            display: inline-flex;
            align-items: center;
            gap: 4px;
        }

        .badge-score.green {
            background: rgba(16, 185, 129, 0.15) !important;
            color: #10b981 !important;
            border: 1px solid #10b981 !important;
        }

        .badge-score.orange, .badge-score.high {
            background: rgba(245, 158, 11, 0.15) !important;
            color: #f59e0b !important;
            border: 1px solid #f59e0b !important;
        }

        .badge-score.red {
            background: rgba(239, 68, 68, 0.15) !important;
            color: #ef4444 !important;
            border: 1px solid #ef4444 !important;
        }

        .opp-entity-name {
            font-size: 15px;
            font-weight: 700;
            color: var(--text-main);
        }

        .opp-badges {
            display: flex;
            align-items: center;
            gap: 6px;
        }

        .badge-tag {
            font-size: 10.5px;
            font-weight: 600;
            background: var(--tag-bg);
            color: var(--text-muted);
            border: 1px solid var(--border);
            padding: 2px 7px;
            border-radius: 4px;
        }

        .badge-topic {
            font-size: 10.5px;
            font-weight: 600;
            background: rgba(56, 189, 248, 0.1);
            color: var(--accent-blue);
            border: 1px solid rgba(56, 189, 248, 0.25);
            padding: 2px 7px;
            border-radius: 4px;
        }

        .opp-keyword {
            font-size: 12.5px;
            color: var(--accent-blue);
            font-style: italic;
        }

        .opp-summary {
            font-size: 12.5px;
            line-height: 1.5;
            color: var(--text-muted);
            user-select: text;
        }

        /* Settings View */
        .settings-card {
            background: var(--bg-card);
            border: 1px solid var(--border);
            border-radius: 14px;
            padding: 24px;
            max-width: 100%;
            display: flex;
            flex-direction: column;
            gap: 18px;
            box-shadow: var(--shadow-card);
        }

        .settings-grid {
            display: grid;
            grid-template-columns: repeat(2, 1fr);
            gap: 20px;
        }

        @media (max-width: 900px) {
            .settings-grid {
                grid-template-columns: 1fr;
            }
        }

        .settings-api-card {
            background: var(--bg-input);
            border: 1px solid var(--border);
            border-radius: 12px;
            padding: 16px;
            display: flex;
            flex-direction: column;
            gap: 12px;
            transition: all 0.2s ease;
        }

        .settings-api-card:hover {
            border-color: var(--border-hover);
        }

        .api-card-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
            padding-bottom: 8px;
            border-bottom: 1px solid var(--border);
        }

        .api-card-title {
            font-size: 13px;
            font-weight: 700;
            display: flex;
            align-items: center;
            gap: 6px;
        }

        .api-card-hint {
            font-size: 11.5px;
            color: var(--text-muted);
            line-height: 1.45;
            min-height: 34px;
        }

        .form-group {
            display: flex;
            flex-direction: column;
            gap: 6px;
        }

        .form-group label {
            font-size: 13px;
            font-weight: 700;
            color: var(--text-main);
        }

        .form-group .form-hint {
            font-size: 12px;
            color: var(--text-muted);
            line-height: 1.4;
        }

        .input-row {
            display: flex;
            gap: 10px;
        }

        .form-input {
            flex: 1;
            padding: 10px 14px;
            background: var(--bg-input);
            border: 1px solid var(--border);
            border-radius: 8px;
            color: var(--text-main);
            font-size: 13px;
            outline: none;
        }

        .form-input:focus {
            border-color: var(--primary);
        }

        /* Export Success Modal */
        .modal-overlay {
            position: fixed;
            top: 0; left: 0; right: 0; bottom: 0;
            background: rgba(0, 0, 0, 0.7);
            backdrop-filter: blur(8px);
            display: none;
            align-items: center;
            justify-content: center;
            z-index: 1000;
        }

        .modal-overlay.show {
            display: flex;
        }

        .modal-card {
            background: var(--bg-card);
            border: 1px solid var(--border);
            border-radius: 16px;
            padding: 24px 28px;
            max-width: 600px;
            width: 90%;
            box-shadow: 0 20px 50px rgba(0,0,0,0.5);
            display: flex;
            flex-direction: column;
            gap: 16px;
        }

        .modal-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
        }

        .modal-title {
            font-size: 16px;
            font-weight: 800;
            color: var(--primary);
            display: flex;
            align-items: center;
            gap: 8px;
        }

        .modal-close-btn {
            background: transparent;
            border: none;
            font-size: 20px;
            color: var(--text-muted);
            cursor: pointer;
        }

        .modal-path-box {
            background: var(--bg-input);
            border: 1px solid var(--border);
            border-radius: 10px;
            padding: 12px 16px;
            display: flex;
            flex-direction: column;
            gap: 6px;
        }

        .path-label {
            font-size: 11px;
            color: var(--text-dim);
            font-weight: 700;
            text-transform: uppercase;
        }

        .path-text {
            font-size: 12.5px;
            color: var(--accent-blue);
            font-family: 'JetBrains Mono', monospace;
            word-break: break-all;
            user-select: text;
        }

        .modal-actions {
            display: flex;
            align-items: center;
            justify-content: flex-end;
            gap: 10px;
            margin-top: 4px;
        }

        .spinner {
            display: inline-block;
            width: 14px;
            height: 14px;
            border: 2px solid rgba(255,255,255,0.3);
            border-radius: 50%;
            border-top-color: #fff;
            animation: spin 0.8s linear infinite;
        }

        @keyframes spin {
            to { transform: rotate(360deg); }
        }

        /* ============================================================
           MOBILE & TABLET RESPONSIVE DESIGN (Tối ưu giao diện điện thoại)
           ============================================================ */
                /* ============================================================
           RESPONSIVE LAYOUT CLASSES (DESKTOP DEFAULT)
           ============================================================ */
        .topic-select-panel {
            margin-bottom: 14px;
            background: var(--bg-input);
            border: 1px solid var(--border);
            border-radius: 10px;
            padding: 12px 16px;
            box-sizing: border-box;
            width: 100%;
        }

        .topic-panel-label {
            font-size: 12.5px;
            font-weight: 800;
            color: var(--text-main);
            display: block;
            margin-bottom: 6px;
        }

        .topic-panel-desc {
            font-size: 11.5px;
            color: var(--text-muted);
            margin-top: 6px;
            line-height: 1.4;
        }

        .form-select-styled {
            width: 100%;
            max-width: 100%;
            box-sizing: border-box;
            font-weight: 700;
            font-size: 13.5px;
            color: var(--primary);
            background: var(--bg-card);
            cursor: pointer;
            text-overflow: ellipsis;
            overflow: hidden;
            white-space: nowrap;
        }

        .trend-params-grid {
            display: grid;
            grid-template-columns: 1fr 1fr 1.2fr;
            gap: 16px;
            align-items: end;
            width: 100%;
            box-sizing: border-box;
        }

        .trend-params-grid .param-group,
        .trend-params-grid .param-slider {
            width: 100%;
            box-sizing: border-box;
        }

        .action-btn-row {
            display: flex;
            gap: 12px;
            margin-top: 18px;
            align-items: center;
            width: 100%;
            box-sizing: border-box;
        }

        .action-btn-row #btnRunAll {
            font-size: 14px;
            padding: 12px 28px;
            font-weight: 800;
        }

        .action-hint {
            font-size: 11.5px;
            color: var(--text-muted);
            margin-left: auto;
        }

        .seed-input-row {
            display: flex;
            gap: 10px;
            align-items: center;
            width: 100%;
            box-sizing: border-box;
        }

        .seed-input-row input {
            flex: 1;
            font-weight: 700;
            font-size: 13.5px;
            padding: 10px 14px;
        }

        .btn-run-deep {
            padding: 10px 22px;
            font-weight: 800;
            font-size: 13px;
            white-space: nowrap;
            background: linear-gradient(135deg, #0284c7, #0ea5e9);
        }

        .deep-params-grid {
            display: grid;
            grid-template-columns: 1.2fr 1fr 1fr 1.2fr;
            gap: 14px;
            background: var(--bg-input);
            border: 1px solid var(--border);
            border-radius: 10px;
            padding: 12px 14px;
            width: 100%;
            box-sizing: border-box;
        }

        .deep-params-grid .param-group,
        .deep-params-grid .param-slider {
            width: 100%;
            box-sizing: border-box;
        }

        /* ============================================================
           MOBILE & TABLET RESPONSIVE DESIGN (<= 768px)
           ============================================================ */
        @media (max-width: 768px) {
            *, *::before, *::after {
                box-sizing: border-box !important;
            }

            html, body {
                height: auto !important;
                min-height: 100vh !important;
                width: 100% !important;
                max-width: 100vw !important;
                overflow-x: hidden !important;
                overflow-y: auto !important;
                -webkit-overflow-scrolling: touch;
            }

            /* 1. Top Navbar */
            .navbar {
                height: auto !important;
                min-height: auto !important;
                padding: 8px 10px 6px 10px !important;
                display: flex !important;
                flex-wrap: wrap !important;
                justify-content: space-between !important;
                align-items: center !important;
                gap: 6px !important;
                position: sticky !important;
                top: 0;
                z-index: 999;
                box-shadow: 0 4px 16px rgba(0,0,0,0.2);
                width: 100% !important;
                box-sizing: border-box !important;
            }

            .brand-box {
                order: 1;
                gap: 8px !important;
            }

            .brand-icon {
                width: 30px !important;
                height: 30px !important;
                font-size: 15px !important;
                border-radius: 8px !important;
            }

            .brand-title {
                font-size: 13px !important;
                gap: 4px !important;
            }

            .model-badge {
                font-size: 8.5px !important;
                padding: 1px 5px !important;
            }

            .brand-subtitle {
                display: none !important;
            }

            .nav-right {
                order: 2;
                gap: 6px !important;
            }

            .theme-btn {
                padding: 4px 8px !important;
                font-size: 11px !important;
            }

            .theme-btn span#themeText {
                display: none !important;
            }

            .nav-status {
                font-size: 10px !important;
                padding: 3px 8px !important;
                max-width: 140px;
                white-space: nowrap;
                overflow: hidden;
                text-overflow: ellipsis;
            }

            /* Scrollable Tab Bar */
            .nav-tabs {
                order: 3;
                width: 100% !important;
                display: flex !important;
                overflow-x: auto !important;
                white-space: nowrap !important;
                padding: 4px 2px !important;
                gap: 4px !important;
                border-radius: 10px !important;
                scrollbar-width: none;
                -webkit-overflow-scrolling: touch;
                box-sizing: border-box !important;
            }

            .nav-tabs::-webkit-scrollbar {
                display: none;
            }

            .nav-btn {
                flex-shrink: 0 !important;
                padding: 6px 10px !important;
                font-size: 11px !important;
                border-radius: 6px !important;
                gap: 4px !important;
            }

            /* 2. Content Container */
            .content-area {
                height: auto !important;
                overflow-y: visible !important;
                padding: 8px 8px 24px 8px !important;
                width: 100% !important;
                max-width: 100vw !important;
                box-sizing: border-box !important;
            }

            .tab-pane {
                padding: 0 !important;
                height: auto !important;
                width: 100% !important;
                max-width: 100% !important;
                box-sizing: border-box !important;
                display: none;
            }

            .tab-pane.active {
                display: block !important;
            }

            /* 3. Metrics Grid (2x2) */
            .metrics-grid {
                grid-template-columns: repeat(2, 1fr) !important;
                gap: 8px !important;
                margin-bottom: 10px !important;
                width: 100% !important;
                box-sizing: border-box !important;
            }

            .metric-card {
                padding: 10px 12px !important;
                border-radius: 12px !important;
                box-sizing: border-box !important;
            }

            .metric-header {
                font-size: 10px !important;
            }

            .metric-label {
                font-size: 10px !important;
            }

            .metric-value {
                font-size: 20px !important;
            }

            /* 4. Tab 1: Google Trending Controls */
            .prompt-panel,
            .control-card {
                padding: 12px 10px !important;
                border-radius: 12px !important;
                margin-bottom: 10px !important;
                width: 100% !important;
                max-width: 100% !important;
                box-sizing: border-box !important;
                overflow: hidden !important;
            }

            .prompt-title {
                flex-wrap: wrap !important;
                gap: 4px !important;
                font-size: 12.5px !important;
            }

            .prompt-title span {
                word-break: break-word !important;
            }

            .topic-select-panel {
                padding: 10px 10px !important;
                margin-bottom: 10px !important;
                width: 100% !important;
                max-width: 100% !important;
                box-sizing: border-box !important;
            }

            /* FIX: Full width & stretch on mobile */
            .trend-params-grid,
            div[style*="grid-template-columns: 1fr 1fr 1.2fr"] {
                display: flex !important;
                flex-direction: column !important;
                align-items: stretch !important;
                justify-content: flex-start !important;
                gap: 10px !important;
                width: 100% !important;
                max-width: 100% !important;
                margin: 0 !important;
                padding: 0 !important;
                box-sizing: border-box !important;
            }

            .trend-params-grid .param-group,
            .trend-params-grid .param-slider,
            .trend-params-grid .form-group,
            .trend-params-grid .slider-box,
            .trend-params-grid > div {
                width: 100% !important;
                max-width: 100% !important;
                align-self: stretch !important;
                margin: 0 !important;
                box-sizing: border-box !important;
            }

            .trend-params-grid .param-slider,
            .trend-params-grid .slider-box {
                padding: 10px 12px !important;
                background: var(--bg-input) !important;
                border: 1px solid var(--border) !important;
                border-radius: 8px !important;
                width: 100% !important;
                box-sizing: border-box !important;
            }

            /* FIX: Universal Form Inputs & Selects */
            .form-input,
            .form-select-styled,
            select.form-input,
            input.form-input,
            select,
            input[type="text"] {
                width: 100% !important;
                max-width: 100% !important;
                min-width: 0 !important;
                box-sizing: border-box !important;
                font-size: 13px !important;
                min-height: 44px !important;
                padding: 8px 12px !important;
                margin: 0 !important;
                text-overflow: ellipsis !important;
                overflow: hidden !important;
                white-space: nowrap !important;
            }

            .slider-box input[type="range"] {
                width: 100% !important;
                max-width: 100% !important;
                box-sizing: border-box !important;
                margin: 8px 0 4px 0 !important;
            }

            /* FIX: Action Buttons Full Width */
            .action-btn-row,
            div[style*="margin-top: 18px; align-items: center;"] {
                display: flex !important;
                flex-direction: column !important;
                align-items: stretch !important;
                gap: 8px !important;
                width: 100% !important;
                max-width: 100% !important;
                margin-top: 12px !important;
                box-sizing: border-box !important;
            }

            .action-btn-row button,
            .action-btn-row .btn,
            div[style*="margin-top: 18px; align-items: center;"] button {
                width: 100% !important;
                min-height: 48px !important;
                font-size: 13.5px !important;
                font-weight: 800 !important;
                justify-content: center !important;
                text-align: center !important;
                padding: 12px 14px !important;
                box-sizing: border-box !important;
            }

            .action-hint {
                font-size: 11px !important;
                text-align: center !important;
                margin: 4px 0 0 0 !important;
                display: block !important;
                width: 100% !important;
                line-height: 1.4 !important;
            }

            /* 5. Tab 2: Deep Search Controls */
            .seed-input-row,
            div[style*="display: flex; gap: 10px;"] {
                display: flex !important;
                flex-direction: column !important;
                align-items: stretch !important;
                gap: 8px !important;
                width: 100% !important;
                box-sizing: border-box !important;
            }

            .seed-input-row input,
            .seed-input-row button,
            .btn-run-deep {
                width: 100% !important;
                min-height: 46px !important;
                box-sizing: border-box !important;
            }

            .deep-params-grid,
            div[style*="grid-template-columns: 1.2fr 1fr 1fr 1.2fr"] {
                display: flex !important;
                flex-direction: column !important;
                align-items: stretch !important;
                gap: 10px !important;
                width: 100% !important;
                max-width: 100% !important;
                padding: 10px 10px !important;
                box-sizing: border-box !important;
            }

            .deep-params-grid .param-group,
            .deep-params-grid .param-slider,
            .deep-params-grid .form-group,
            .deep-params-grid .slider-box,
            .deep-params-grid > div {
                width: 100% !important;
                max-width: 100% !important;
                align-self: stretch !important;
                margin: 0 !important;
                box-sizing: border-box !important;
            }

            /* 6. Tab 3: Database & Filters */
            .filter-row {
                flex-direction: column !important;
                align-items: stretch !important;
                gap: 8px !important;
                padding: 10px !important;
                border-radius: 12px !important;
                width: 100% !important;
                box-sizing: border-box !important;
            }

            .filter-group-left,
            .filter-group-right {
                flex-direction: column !important;
                align-items: stretch !important;
                width: 100% !important;
                gap: 8px !important;
                box-sizing: border-box !important;
            }

            .topic-filter-box {
                width: 100% !important;
                box-sizing: border-box !important;
            }

            .topic-dropdown,
            .search-input {
                width: 100% !important;
                font-size: 13px !important;
                min-height: 44px !important;
                box-sizing: border-box !important;
            }

            .filter-group-right button,
            .filter-group-left button {
                width: 100% !important;
                min-height: 44px !important;
                justify-content: center !important;
                box-sizing: border-box !important;
            }

            .cards-list {
                gap: 10px !important;
                width: 100% !important;
                box-sizing: border-box !important;
            }

            .opp-card {
                padding: 12px !important;
                border-radius: 12px !important;
                width: 100% !important;
                box-sizing: border-box !important;
            }

            .opp-card-header {
                flex-direction: column !important;
                align-items: flex-start !important;
                gap: 6px !important;
            }

            .opp-title-box {
                flex-wrap: wrap !important;
                gap: 6px !important;
            }

            .opp-badges {
                flex-wrap: wrap !important;
                gap: 4px !important;
            }

            .badge-topic, .badge-tag {
                font-size: 10px !important;
                padding: 2px 7px !important;
            }

            .opp-summary {
                font-size: 12px !important;
                line-height: 1.5 !important;
            }

            /* 7. Tab 4: Settings */
            .settings-card {
                padding: 12px 10px !important;
                border-radius: 12px !important;
                width: 100% !important;
                box-sizing: border-box !important;
            }

            .settings-grid {
                grid-template-columns: 1fr !important;
                gap: 10px !important;
                width: 100% !important;
                box-sizing: border-box !important;
            }

            .settings-api-card {
                padding: 10px !important;
                width: 100% !important;
                box-sizing: border-box !important;
            }

            .input-row {
                flex-direction: column !important;
                gap: 8px !important;
                width: 100% !important;
                box-sizing: border-box !important;
            }

            .btn {
                min-height: 46px !important;
                font-size: 13.5px !important;
                padding: 10px 14px !important;
                width: 100% !important;
                justify-content: center !important;
                box-sizing: border-box !important;
            }

            /* 8. Console Logs */
            .console-card, .console-container {
                height: 300px !important;
                max-height: 42vh !important;
                border-radius: 12px !important;
                width: 100% !important;
                box-sizing: border-box !important;
            }

            .console-header {
                padding: 8px 10px !important;
                flex-wrap: wrap !important;
                gap: 6px !important;
            }

            .console-body {
                padding: 8px 10px !important;
                font-size: 11.5px !important;
            }

            /* 9. Modal Windows */
            .modal-card {
                width: 95% !important;
                max-width: 95% !important;
                padding: 16px 12px !important;
                border-radius: 14px !important;
                gap: 12px !important;
                box-sizing: border-box !important;
            }

            .modal-actions {
                flex-direction: column !important;
                gap: 8px !important;
                align-items: stretch !important;
                width: 100% !important;
            }

            .modal-actions .btn {
                width: 100% !important;
            }
        }
            /* ============================================================
           PRO UI — TAB THUỐC SỈ (THUOCSI.VN TPCN DASHBOARD & TABLE)
           ============================================================ */
        .ts-kpi-grid {
            display: grid;
            grid-template-columns: repeat(5, minmax(0, 1fr));
            gap: 12px;
            margin-bottom: 14px;
        }
        .ts-kpi-card {
            background: var(--bg-card);
            border: 1px solid var(--border);
            border-radius: 12px;
            padding: 13px 16px;
            display: flex;
            flex-direction: column;
            gap: 4px;
            box-shadow: var(--shadow-card);
            position: relative;
        }
        .ts-kpi-card.accent-green { border-left: 4px solid #10b981; }
        .ts-kpi-card.accent-amber { border-left: 4px solid #f59e0b; }
        .ts-kpi-card.accent-red { border-left: 4px solid #ef4444; }
        .ts-kpi-card.accent-blue { border-left: 4px solid #38bdf8; }
        .ts-kpi-label {
            font-size: 11px;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.45px;
            color: var(--text-muted);
            display: flex;
            justify-content: space-between;
            align-items: center;
        }
        .ts-kpi-val {
            font-size: 24px;
            font-weight: 900;
            letter-spacing: -0.5px;
            color: var(--text-main);
        }
        .ts-progress-wrap {
            display: flex;
            align-items: center;
            gap: 12px;
            padding: 10px 14px;
            border-radius: 10px;
            background: var(--bg-input);
            border: 1px solid var(--border);
            margin-bottom: 12px;
            flex-wrap: wrap;
        }
        .ts-progress-bar-bg {
            flex: 1;
            min-width: 140px;
            height: 7px;
            border-radius: 99px;
            background: rgba(148, 163, 184, 0.22);
            overflow: hidden;
        }
        .ts-progress-bar-fill {
            height: 100%;
            width: 0%;
            border-radius: 99px;
            background: linear-gradient(90deg, #10b981, #38bdf8);
            transition: width 0.35s ease;
        }
        .ts-pill-bar {
            display: flex;
            gap: 6px;
            flex-wrap: wrap;
            align-items: center;
        }
        .ts-filter-pill {
            padding: 6px 12px;
            border-radius: 99px;
            border: 1px solid var(--border);
            background: var(--bg-input);
            color: var(--text-muted);
            font-size: 12px;
            font-weight: 700;
            cursor: pointer;
            transition: all 0.15s ease;
        }
        .ts-filter-pill:hover { border-color: var(--primary); color: var(--text-main); }
        .ts-filter-pill.active {
            background: var(--primary);
            border-color: var(--primary);
            color: #fff;
            box-shadow: 0 2px 8px rgba(16, 185, 129, 0.28);
        }
        .ts-table-wrap {
            width: 100%;
            overflow-x: auto;
            max-height: 580px;
            overflow-y: auto;
            border: 1px solid var(--border);
            border-radius: 12px;
            background: var(--bg-card);
        }
        .ts-table {
            width: 100%;
            border-collapse: collapse;
            font-size: 12.5px;
            text-align: left;
        }
        .ts-table thead th {
            position: sticky;
            top: 0;
            z-index: 2;
            background: var(--bg-input);
            color: var(--text-muted);
            font-size: 11px;
            font-weight: 800;
            text-transform: uppercase;
            letter-spacing: 0.45px;
            padding: 11px 12px;
            border-bottom: 1px solid var(--border);
            white-space: nowrap;
        }
        .ts-table tbody tr {
            border-bottom: 1px solid var(--border);
            transition: background 0.12s ease;
        }
        .ts-table tbody tr:hover {
            background: rgba(56, 189, 248, 0.05);
        }
        .ts-table tbody td {
            padding: 12px;
            vertical-align: top;
        }
        .ts-prod-cell {
            display: flex;
            gap: 11px;
            align-items: flex-start;
            min-width: 260px;
        }
        .ts-thumb {
            width: 46px;
            height: 46px;
            border-radius: 9px;
            object-fit: cover;
            border: 1px solid var(--border);
            background: #fff;
            flex-shrink: 0;
        }
        .ts-thumb-fallback {
            width: 46px;
            height: 46px;
            border-radius: 9px;
            border: 1px solid var(--border);
            background: var(--bg-input);
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 20px;
            flex-shrink: 0;
        }
        .ts-prod-name {
            font-weight: 800;
            font-size: 13px;
            color: var(--text-main);
            text-decoration: none;
            line-height: 1.35;
            display: block;
        }
        .ts-prod-name:hover { color: var(--primary); text-decoration: underline; }
        .ts-prod-meta {
            font-size: 11px;
            color: var(--text-muted);
            margin-top: 4px;
            line-height: 1.4;
        }
        .ts-verdict-box {
            display: inline-flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            padding: 7px 12px;
            border-radius: 10px;
            min-width: 114px;
            text-align: center;
            white-space: nowrap;
        }
        .ts-verdict-sell { background: rgba(16,185,129,0.13); border: 1.5px solid #10b981; color: #059669; }
        .ts-verdict-consider { background: rgba(245,158,11,0.13); border: 1.5px solid #f59e0b; color: #d97706; }
        .ts-verdict-skip { background: rgba(239,68,68,0.11); border: 1.5px solid #ef4444; color: #dc2626; }
        .ts-score-num { font-size: 16px; font-weight: 900; line-height: 1.1; white-space: nowrap; }
        .ts-score-lbl { font-size: 10.5px; font-weight: 800; margin-top: 3px; white-space: nowrap; letter-spacing: 0.2px; }
        .ts-sugg-tag {
            display: inline-block;
            font-size: 11px;
            padding: 2px 8px;
            border-radius: 99px;
            background: var(--bg-input);
            border: 1px solid var(--border);
            color: var(--text-main);
            margin: 2px 4px 2px 0;
        }
        .ts-action-btn {
            padding: 5px 9px;
            border-radius: 7px;
            border: 1px solid var(--border);
            background: var(--bg-input);
            color: var(--text-main);
            font-size: 11px;
            font-weight: 700;
            cursor: pointer;
            text-decoration: none;
            display: inline-block;
            white-space: nowrap;
        }
        .ts-action-btn:hover { border-color: var(--primary); color: var(--primary); }
        @media (max-width: 980px) {
            .ts-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        }
    </style>

</head>
<body>
    <!-- Top Navbar -->
    <div class="navbar">
        <div class="brand-box">
            <div class="brand-icon">🌿</div>
            <div>
                <div class="brand-title">
                    <span>SCRAPING TOOL KEYWORD</span>
                    <span class="model-badge" style="background: rgba(56, 189, 248, 0.15); color: var(--accent-blue); border: 1px solid rgba(56, 189, 248, 0.35);">Antigravity IDE AI</span>
                </div>
                <div class="brand-subtitle">Bộ công cụ đãi vàng từ khóa • SQLite Local Storage</div>
            </div>
        </div>

        <div class="nav-tabs">
            <button id="nav-btn-dashboard" class="nav-btn active" onclick="switchTab('dashboard')">
                <span class="tab-icon">🔥</span> <span class="tab-label">Trending</span>
            </button>
            <button id="nav-btn-deepsearch" class="nav-btn" onclick="switchTab('deepsearch')">
                <span class="tab-icon">🔎</span> <span class="tab-label">Từ Khóa</span>
            </button>
            <button id="nav-btn-database" class="nav-btn" onclick="switchTab('database')">
                <span class="tab-icon">💎</span> <span class="tab-label">Kho Vàng</span>
            </button>
            <button id="nav-btn-review" class="nav-btn" onclick="switchTab('review')">
                <span class="tab-icon">🛡️</span> <span class="tab-label">Soi Review</span>
            </button>
            <button id="nav-btn-thuocsi" class="nav-btn" onclick="switchTab('thuocsi')">
                <span class="tab-icon">💊</span> <span class="tab-label">Thuốc Sỉ</span>
            </button>
            <button id="nav-btn-settings" class="nav-btn" onclick="switchTab('settings')">
                <span class="tab-icon">⚙️</span> <span class="tab-label">Cài Đặt</span>
            </button>
        </div>

        <div class="nav-right">
            <button id="themeToggleBtn" class="theme-btn" onclick="toggleTheme()">
                <span id="themeIcon">☀️</span>
                <span id="themeText">Giao diện Sáng</span>
            </button>

            <div id="statusBadge" class="nav-status dry">
                <div class="status-dot"></div>
                <span id="statusText">Chế độ Dry-Run (Chưa nhập key)</span>
            </div>
        </div>
    </div>

    <!-- Main View Container -->
    <div class="content-area">
        <!-- TAB 1: DASHBOARD -->
        <div id="tab-dashboard" class="tab-pane active">
            <div class="metrics-grid">
                <div class="metric-card">
                    <div class="metric-header">
                        <span class="metric-label">Từ Khóa Thô</span>
                        <span class="metric-icon">📥</span>
                    </div>
                    <div id="mRaw" class="metric-value">0</div>
                </div>
                <div class="metric-card blue">
                    <div class="metric-header">
                        <span class="metric-label">Sweet Spot Lọt Lưới</span>
                        <span class="metric-icon">🎯</span>
                    </div>
                    <div id="mFiltered" class="metric-value">0</div>
                </div>
                <div class="metric-card green">
                    <div class="metric-header">
                        <span class="metric-label">Đã Phân Tích AI</span>
                        <span class="metric-icon">🤖</span>
                    </div>
                    <div id="mAnalyzed" class="metric-value">0</div>
                </div>
                <div class="metric-card gold">
                    <div class="metric-header">
                        <span class="metric-label">Cơ Hội Vàng (≥ 7.0)</span>
                        <span class="metric-icon">💎</span>
                    </div>
                    <div id="mGems" class="metric-value">0</div>
                </div>
            </div>

            <!-- TẦNG 1: BỘ ĐIỀU KHIỂN GOOGLE TRENDING VIỆT NAM -->
            <div class="prompt-panel" style="background: var(--bg-card); border: 1px solid var(--border); border-radius: 14px; padding: 18px 22px;">
                <div class="prompt-header" style="margin-bottom: 12px;">
                    <div class="prompt-title" style="display: flex; align-items: center; gap: 8px;">
                        <span style="font-size: 18px;">🔥</span>
                        <span style="font-weight: 800; font-size: 14px; color: var(--primary);">NGUỒN TẦNG 1: GOOGLE TRENDING VIỆT NAM (TRENDS.GOOGLE.COM/TRENDING?GEO=VN)</span>
                        <span class="prompt-badge" style="background: rgba(16, 185, 129, 0.15); color: var(--primary); border: 1px solid rgba(16, 185, 129, 0.3);">Realtime Data</span>
                    </div>
                </div>
                
                <!-- BỘ CHỌN CHỦ ĐỀ NGÀNH HÀNG -->
                <div class="topic-select-panel">
                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; flex-wrap: wrap; gap: 6px;">
                        <label class="topic-panel-label" style="margin-bottom: 0;">
                            🎯 CHỌN NGÀNH HÀNG / CHỦ ĐỀ NGHIÊN CỨU:
                        </label>
                        <div style="display: flex; gap: 6px; align-items: center;">
                            <button class="btn btn-secondary" onclick="loadResearchTopics(true)" title="Đồng bộ tức thì chủ đề mới tạo từ Antigravity IDE / MCP" style="font-size: 11.5px; padding: 4px 10px; min-height: 28px; width: auto; gap: 4px; font-weight: 700; color: var(--accent-blue); border-color: rgba(56, 189, 248, 0.4); background: rgba(56, 189, 248, 0.08);">
                                🔄 Đồng Bộ
                            </button>
                            <button class="btn btn-secondary" onclick="openTopicManagerModal()" style="font-size: 11.5px; padding: 4px 10px; min-height: 28px; width: auto; gap: 4px; font-weight: 700; color: var(--primary); border-color: rgba(16, 185, 129, 0.4); background: rgba(16, 185, 129, 0.08);">
                                ⚙️ Quản Lý Chủ Đề
                            </button>
                        </div>
                    </div>
                    <select id="selectTopicMode" class="form-input form-select-styled" onchange="onTopicModeChanged()">
                        <option value="topic_1" selected>🌿 Da Liễu & Dược Mỹ Phẩm</option>
                        <option value="topic_2">⚡ Đồ Điện Tử Gia Dụng</option>
                    </select>
                    <div id="topicDescText" class="topic-panel-desc">
                        Tầng 1 cào xu hướng Google Trends theo Khối lượng tìm kiếm bạn chọn. Tầng 2 (Serper.dev) sẽ lọc chuẩn xác theo ngành hàng đã chọn và loại bỏ toàn bộ các trend không liên quan.
                    </div>
                </div>

                <!-- LƯỚI THIẾT LẬP THAM SỐ GOOGLE TRENDS -->
                <div class="trend-params-grid">
                    <div class="form-group param-group">
                        <label style="font-size: 12px; font-weight: 700;">📊 Khối lượng tìm kiếm tối thiểu (Search Volume):</label>
                        <select id="selectMinVolume" class="form-input form-select-styled">
                            <option value="0">Tất cả xu hướng (Volume ≥ 0)</option>
                            <option value="500">≥ 500+ lượt tìm kiếm</option>
                            <option value="1000" selected>≥ 1.000+ lượt tìm kiếm (Khuyên dùng)</option>
                            <option value="2000">≥ 2.000+ lượt tìm kiếm</option>
                            <option value="5000">≥ 5.000+ lượt tìm kiếm</option>
                            <option value="10000">≥ 10.000+ (10 N+) lượt tìm kiếm</option>
                            <option value="20000">≥ 20.000+ (20 N+) lượt tìm kiếm</option>
                            <option value="50000">≥ 50.000+ (50 N+) lượt tìm kiếm</option>
                        </select>
                    </div>

                    <div class="form-group param-group">
                        <label style="font-size: 12px; font-weight: 700;">⏱️ Khung thời gian Google Trends:</label>
                        <select id="selectTrendHours" class="form-input form-select-styled">
                            <option value="720">30 ngày qua (1 tháng - Toàn diện nhất)</option>
                            <option value="168" selected>7 ngày qua (Mặc định - 700+ xu hướng)</option>
                            <option value="48">48 giờ qua</option>
                            <option value="24">24 giờ qua</option>
                        </select>
                    </div>

                    <div class="slider-box param-slider">
                        <div class="slider-header" style="margin-bottom: 6px;">
                            <span style="font-size: 12px;">Giới hạn phân tích AI (Tầng 3):</span>
                            <b id="valAi" style="font-size: 13px; color: var(--primary);">15 từ khóa</b>
                        </div>
                        <input type="range" id="sliderAi" min="5" max="40" step="5" value="15" oninput="document.getElementById('valAi').innerText = this.value + ' từ khóa'">
                    </div>
                </div>

                <!-- HÀNG NÚT BẤM BẮT ĐẦU -->
                <div class="action-btn-row">
                    <button id="btnRunAll" class="btn btn-primary" onclick="startFullPipeline()">
                        <span id="runSpinner" style="display: none;" class="spinner"></span>
                        <span id="runText">🚀 QUÉT GOOGLE TRENDING & CHẠY 4 TẦNG</span>
                    </button>
                    <button class="btn btn-secondary" onclick="exportCsv()">
                        📊 Xuất File CSV
                    </button>
                    <span class="action-hint">
                        💡 Không cần gõ Prompt — Tự bắt sóng xu hướng & lọc chuẩn ngành hàng!
                    </span>
                </div>
            </div>

            <!-- TIẾN ĐỘ THỰC THI THỜI GIAN THỰC (PROGRESS BAR) -->
            <div id="trendProgressContainer" style="display: none; margin-bottom: 12px; background: var(--bg-card); border: 1px solid var(--border); border-radius: 10px; padding: 10px 14px;">
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                    <span id="trendProgressText" style="font-size: 12px; font-weight: 700; color: var(--text-main);">Đang thu thập và phân tích xu hướng...</span>
                    <span id="trendProgressPercent" style="font-size: 12.5px; font-weight: 800; color: var(--primary);">0%</span>
                </div>
                <div style="width: 100%; height: 7px; background: var(--bg-input); border-radius: 4px; overflow: hidden;">
                    <div id="trendProgressBar" style="width: 0%; height: 100%; background: linear-gradient(90deg, #10b981, #06b6d4); transition: width 0.3s ease; border-radius: 4px;"></div>
                </div>
            </div>

            <div class="console-container">
                <div class="console-header">
                    <span>📋 NHẬT KÝ THỰC THI THỜI GIAN THỰC (LIVE ACTIVITY FEED):</span>
                    <div style="display: flex; gap: 8px;">
                        <button class="btn btn-secondary" style="padding: 3px 8px; font-size: 11px;" onclick="clearConsole()">Xóa Log</button>
                    </div>
                </div>
                <div id="consoleBody" class="console-body">
                    <div class="log-phase-banner t3">
                        <span class="phase-tag">SẴN SÀNG</span>
                        <span class="phase-title">=== HỆ THỐNG ĐÃ SẴN SÀNG • ANTIGRAVITY IDE (0Đ API KEY) ===</span>
                    </div>
                    <div class="log-line">
                        <span class="log-time">INFO</span>
                        <span>Nhập Custom Prompt hoặc nhấn "CHẠY TOÀN BỘ 4 TẦNG" để bắt đầu quét và phân tích.</span>
                    </div>
                </div>
            </div>
        </div>

        <!-- TAB 2: DEEP KEYWORD SEARCH (SERPER.DEV & REALTIME GEO) -->
        <div id="tab-deepsearch" class="tab-pane">
            <div class="control-card" style="margin-bottom: 16px;">
                <div class="control-header" style="margin-bottom: 12px;">
                    <div style="display: flex; align-items: center; gap: 8px;">
                        <span style="font-size: 18px;">🔎</span>
                        <span style="font-weight: 800; font-size: 14px; color: var(--accent-blue);">NGHIÊN CỨU TỪ KHÓA SÂU (SERPER.DEV & GOOGLE REALTIME GEO)</span>
                        <span class="prompt-badge" style="background: rgba(56, 189, 248, 0.15); color: var(--accent-blue); border: 1px solid rgba(56, 189, 248, 0.3);">100% Số Liệu Thật</span>
                    </div>
                </div>

                <!-- Ô NHẬP TỪ KHÓA HẠT GIỐNG -->
                <div style="margin-bottom: 14px;">
                    <label style="font-size: 12.5px; font-weight: 800; color: var(--text-main); display: block; margin-bottom: 6px;">
                        🎯 NHẬP TỪ KHÓA HẠT GIỐNG CẦN ĐÀO SÂU (SEED KEYWORD):
                    </label>
                    <div class="seed-input-row">
                        <input type="text" id="inputDeepKeyword" class="form-input" placeholder="Ví dụ: peel da, meso mụn phan thiết, trị nám tàn nhang, nồi chiên lock&lock...">
                        <button id="btnRunDeep" class="btn btn-primary btn-run-deep" onclick="startDeepSearchPipeline()">
                            <span id="deepRunSpinner" style="display:none;" class="spinner"></span>
                            <span id="deepRunText">🚀 ĐÀO ~100 TỪ KHÓA & PHÂN TÍCH</span>
                        </button>
                    </div>
                    <!-- GỢI Ý MẪU BẤM NHANH -->
                    <div style="display: flex; gap: 7px; margin-top: 8px; flex-wrap: wrap; align-items: center;">
                        <span style="font-size: 11px; color: var(--text-dim); font-weight: 700;">Gợi ý mẫu:</span>
                        <span class="quick-pill" onclick="setDeepSeed('peel da')">🌿 peel da</span>
                        <span class="quick-pill" onclick="setDeepSeed('meso mụn phan thiết')">📍 meso mụn phan thiết</span>
                        <span class="quick-pill" onclick="setDeepSeed('tiêm meso căng bóng')">✨ tiêm meso căng bóng</span>
                        <span class="quick-pill" onclick="setDeepSeed('trị sẹo rỗ chuẩn y khoa')">🔬 trị sẹo rỗ chuẩn y khoa</span>
                        <span class="quick-pill" onclick="setDeepSeed('nồi chiên không dầu hơi nước')">⚡ nồi chiên không dầu hơi nước</span>
                        <span class="quick-pill" onclick="setDeepSeed('máy lọc không khí bù ẩm')">💨 máy lọc không khí bù ẩm</span>
                    </div>
                </div>

                <!-- BỘ LỌC THAM SỐ 4 CỘT -->
                <div class="deep-params-grid">
                    <!-- 1. VỊ TRÍ ĐỊA LÝ -->
                    <div class="form-group">
                        <label style="font-size: 11.5px; font-weight: 700; color: var(--text-main); display: block; margin-bottom: 4px;">📍 Vị trí địa lý (Location / Geo):</label>
                        <select id="selectDeepLocation" class="form-input" style="font-size: 12.5px;">
                            <option value="Phan Thiet, Binh Thuan, Vietnam" selected>Phan Thiết, Bình Thuận (Địa phương cũ)</option>
                            <option value="Phan Thiet, Lam Dong, Vietnam">Phan Thiết, Lâm Đồng (Khu vực mở rộng mới)</option>
                            <option value="Vietnam">Toàn quốc Việt Nam (Toàn diện)</option>
                            <option value="Ho Chi Minh City, Vietnam">TP. Hồ Chí Minh</option>
                            <option value="Hanoi, Vietnam">Hà Nội</option>
                            <option value="Da Nang, Vietnam">Đà Nẵng</option>
                            <option value="Can Tho, Vietnam">Cần Thơ</option>
                            <option value="Hai Phong, Vietnam">Hải Phòng</option>
                            <option value="Nha Trang, Khanh Hoa, Vietnam">Nha Trang, Khánh Hòa</option>
                            <option value="Binh Duong, Vietnam">Bình Dương</option>
                            <option value="Dong Nai, Vietnam">Đồng Nai</option>
                            <option value="Vung Tau, Ba Ria - Vung Tau, Vietnam">Bà Rịa - Vũng Tàu</option>
                        </select>
                    </div>

                    <!-- 2. KHUNG THỜI GIAN GOOGLE -->
                    <div class="form-group">
                        <label style="font-size: 11.5px; font-weight: 700; color: var(--text-main); display: block; margin-bottom: 4px;">⏱️ Thời gian tìm kiếm:</label>
                        <select id="selectDeepTimeRange" class="form-input" style="font-size: 12.5px;">
                            <option value="" selected>Tất cả thời gian (Toàn diện nhất)</option>
                            <option value="qdr:m">1 tháng qua (Xu hướng mới)</option>
                            <option value="qdr:w">7 ngày qua (Mới nhất)</option>
                            <option value="qdr:d">24 giờ qua (Thời gian thực)</option>
                            <option value="qdr:y">1 năm qua (12 tháng qua)</option>
                        </select>
                    </div>

                    <!-- 3. MỤC TIÊU SỐ TỪ KHÓA -->
                    <div class="form-group">
                        <label style="font-size: 11.5px; font-weight: 700; color: var(--text-main); display: block; margin-bottom: 4px;">📊 Số từ khóa muốn thu thập:</label>
                        <select id="selectDeepLimit" class="form-input" style="font-size: 12.5px;">
                            <option value="100" selected>~100 từ khóa thật (Khuyên dùng)</option>
                            <option value="50">~50 từ khóa thật (Nhanh)</option>
                            <option value="150">~150 từ khóa thật</option>
                            <option value="200">~200 từ khóa thật (Sâu)</option>
                        </select>
                    </div>

                    <!-- 4. SLIDER GEMINI PHÂN TÍCH -->
                    <div class="slider-box" style="padding: 6px 12px; margin: 0; display: flex; flex-direction: column; justify-content: center;">
                        <div class="slider-header" style="margin-bottom: 4px;">
                            <span style="font-size: 11px; font-weight: 700;">🤖 AI Phân Tích Sâu:</span>
                            <span id="valDeepAiLimit" class="slider-value" style="font-size: 11.5px; color: var(--accent-blue);">25 từ khóa</span>
                        </div>
                        <input type="range" id="sliderDeepAi" min="10" max="50" step="5" value="25" oninput="document.getElementById('valDeepAiLimit').innerText = this.value + ' từ khóa'">
                    </div>
                </div>
            </div>

            <!-- TIẾN ĐỘ NGHIÊN CỨU SÂU (PROGRESS BAR) -->
            <div id="deepProgressContainer" style="display: none; margin-bottom: 12px; background: var(--bg-card); border: 1px solid var(--border); border-radius: 10px; padding: 10px 14px;">
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                    <span id="deepProgressText" style="font-size: 12px; font-weight: 700; color: var(--text-main);">Đang khởi động phân tích từ khóa sâu...</span>
                    <span id="deepProgressPercent" style="font-size: 12.5px; font-weight: 800; color: var(--primary);">0%</span>
                </div>
                <div style="width: 100%; height: 7px; background: var(--bg-input); border-radius: 4px; overflow: hidden;">
                    <div id="deepProgressBar" style="width: 0%; height: 100%; background: linear-gradient(90deg, #10b981, #06b6d4); transition: width 0.3s ease; border-radius: 4px;"></div>
                </div>
            </div>

            <!-- ACTIVITY FEED / CONSOLE CHO DEEP SEARCH -->
            <div class="console-container">
                <div class="console-header">
                    <span>📋 NHẬT KÝ NGHIÊN CỨU TỪ KHÓA SÂU (LIVE ACTIVITY FEED):</span>
                    <div style="display: flex; gap: 8px;">
                        <button class="btn btn-secondary" style="padding: 3px 8px; font-size: 11px;" onclick="clearDeepConsole()">Xóa Log</button>
                    </div>
                </div>
                <div id="deepConsoleBody" class="console-body">
                    <div class="log-phase-banner t1">
                        <span class="phase-tag">SẴN SÀNG</span>
                        <span class="phase-title">=== TAB NGHIÊN CỨU TỪ KHÓA SÂU • 100% DỮ LIỆU THẬT TỪ GOOGLE & SERPER ===</span>
                    </div>
                    <div class="log-line">
                        <span class="log-time">INFO</span>
                        <span>Nhập từ khóa hạt giống (ví dụ: "peel da" hoặc "meso mụn phan thiết") và nhấn BẮT ĐẦU ĐÀO SÂU để cào ~100 từ khóa thực tế và phân tích cơ hội.</span>
                    </div>
                </div>
            </div>
        </div>

        <!-- TAB 3: DATABASE VIEW -->
        <div id="tab-database" class="tab-pane">
            <div class="filter-row">
                <div class="filter-group-left">
                    <div class="topic-filter-box">
                        <span class="topic-label">📁 Chủ đề:</span>
                        <select id="selectTopicFilter" class="topic-dropdown" onchange="loadOpportunities()">
                            <option value="all">💎 Tất cả chủ đề (Toàn bộ kho dữ liệu)</option>
                        </select>
                    </div>
                    <div class="topic-filter-box">
                        <span class="topic-label">🎯 Ý định:</span>
                        <select id="selectIntentFilter" class="topic-dropdown" onchange="loadOpportunities()" style="min-width: 145px;">
                            <option value="all">🎯 Tất cả ý định</option>
                            <option value="TRANSACTIONAL">🛒 TRANSACTIONAL (Mua/Đặt lịch)</option>
                            <option value="COMMERCIAL">🔍 COMMERCIAL (So sánh/Uy tín)</option>
                            <option value="INFORMATIONAL">📖 INFORMATIONAL (Hỏi đáp)</option>
                        </select>
                    </div>
                    <input type="text" id="searchInput" class="search-input" placeholder="🔍 Tìm kiếm sản phẩm, từ khóa..." onkeyup="if(event.key === 'Enter') loadOpportunities()">
                    <div class="score-filter-box">
                        <span style="font-size: 12.5px; color: var(--text-muted); white-space: nowrap;">Điểm: <b id="valMinScore" style="color: var(--accent-gold)">≥ 6.0</b></span>
                        <input type="range" id="sliderScore" min="1" max="9" step="1" value="6" style="width: 90px; cursor: pointer;" oninput="document.getElementById('valMinScore').innerText = '≥ ' + this.value + '.0'; loadOpportunities()">
                    </div>
                </div>
                
                <div class="filter-group-right">
                    <button class="btn btn-secondary" onclick="loadOpportunities()">🔄 Làm Mới</button>
                    <button class="btn btn-secondary" style="color: var(--primary); border-color: rgba(16, 185, 129, 0.4); font-weight: 700;" onclick="copyAllOpportunitiesText()">📋 Copy Toàn Bộ TXT</button>
                    <button class="btn btn-primary" onclick="exportCsv()">📊 Xuất File Excel/CSV</button>
                    <button class="btn btn-secondary rename-topic-btn" title="Đổi tên chủ đề đang chọn" onclick="renameCurrentTopic()" style="font-weight: 700; color: var(--accent-blue); border-color: rgba(56, 189, 248, 0.4);">✏️ Đổi Tên Chủ Đề</button>
                    <button class="btn btn-secondary delete-topic-btn" title="Xóa đợt quét đang chọn" onclick="deleteCurrentTopic()">🗑️ Xóa Đợt Này</button>
                </div>
            </div>

            <div id="pendingQueueBanner" style="display: none; background: linear-gradient(135deg, rgba(56, 189, 248, 0.16), rgba(16, 185, 129, 0.12)); border: 2px solid rgba(56, 189, 248, 0.55); border-radius: 12px; padding: 16px 20px; margin-bottom: 16px; align-items: center; justify-content: space-between; gap: 14px; flex-wrap: wrap;">
                <div style="display: flex; align-items: center; gap: 14px;">
                    <span style="font-size: 28px;">🤖</span>
                    <div>
                        <div style="font-size: 15px; font-weight: 800; color: var(--accent-blue);">Đang có <span id="pendingQueueCount" style="color: var(--accent-gold); font-size: 17px;">0</span> từ khóa chờ Antigravity IDE phân tích (0đ API Key)</div>
                        <div style="font-size: 13px; color: var(--text-main); margin-top: 4px;">Hãy mở khung chat <b>Antigravity IDE</b> và nhắn: <code style="color: var(--primary); background: rgba(16, 185, 129, 0.15); border: 1px solid rgba(16, 185, 129, 0.35); padding: 2px 8px; border-radius: 5px; font-weight: 800;">phân tích từ khóa mới</code></div>
                    </div>
                </div>
                <div style="display: flex; gap: 8px;">
                    <button class="btn btn-primary" style="font-size: 13px; padding: 8px 16px;" onclick="copyAntigravityCommand()">📋 Copy Lệnh Dán Vào Chat IDE</button>
                </div>
            </div>

            <div id="cardsList" class="cards-list">
                <!-- Danh sách sản phẩm load động -->
            </div>
        </div>

        <!-- TAB 3: CÀI ĐẶT HỆ THỐNG -->
        <!-- TAB 4: SOI REVIEW SHOPEE & TIKTOK SHOP (CHỈ CẦN DÁN LINK HOẶC BOOKMARKLET 1-CLICK) -->
        <div id="tab-review" class="tab-pane">
            <div class="control-card" style="margin-bottom: 16px;">
                <div class="control-header" style="margin-bottom: 12px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;">
                    <div style="display: flex; align-items: center; gap: 8px;">
                        <span style="font-size: 18px;">🛡️</span>
                        <span style="font-weight: 800; font-size: 14px; color: var(--primary);">SOI REVIEW SHOPEE & TIKTOK SHOP — ĐIỂM TIN CẬY (0–100)</span>
                        <span class="prompt-badge" style="background: rgba(16, 185, 129, 0.15); color: var(--primary); border: 1px solid rgba(16, 185, 129, 0.3);">Nội bộ 0đ • SQLite + MCP</span>
                    </div>
                    <div style="display: flex; gap: 8px; flex-wrap: wrap;">
                        <a href="/api/download-chrome-extension" download="SoiReview_Chrome_Extension.zip" class="btn btn-primary" style="text-decoration: none; font-size: 11.5px; padding: 5px 12px; width: auto; font-weight: 800; background: linear-gradient(135deg, #0ea5e9 0%, #2563eb 100%);">
                            🧩 Tải Extension Chrome (.zip)
                        </a>
                        <button class="btn btn-secondary" onclick="loadSampleReviews()" style="font-size: 11.5px; padding: 5px 12px; width: auto; font-weight: 700;">
                            📋 Nạp Dữ Liệu Mẫu Thử Ngay
                        </button>
                    </div>
                </div>

                <!-- Ô NHẬP CHÍNH: CHỈ CẦN DÁN LINK SHOPEE / TIKTOK SHOP -->
                <div style="margin-bottom: 12px;">
                    <label style="font-size: 12.5px; font-weight: 800; display: block; margin-bottom: 6px; color: var(--text-main);">
                        🔗 DÁN LINK SẢN PHẨM SHOPEE HOẶC TIKTOK SHOP:
                    </label>
                    <div style="display: flex; gap: 10px; flex-wrap: wrap;">
                        <input type="text" id="inputReviewUrl" class="form-input" style="flex: 1; min-width: 280px;" placeholder="https://shopee.vn/... hoặc https://shop.tiktok.com/...">
                        <button id="btnRunReviewAudit" class="btn btn-primary" onclick="runReviewAudit()" style="width: auto; padding: 10px 22px; font-weight: 800;">
                            🛡️ SOI REVIEW & CHẤM ĐIỂM NGAY
                        </button>
                    </div>
                </div>

                <!-- TÙY CHỌN NÂNG CAO (THU GỌN MẶC ĐỊNH) -->
                <details id="reviewAdvancedBox" style="background: var(--bg-input); border: 1px solid var(--border); border-radius: 10px; padding: 10px 14px;">
                    <summary style="cursor: pointer; font-size: 12px; font-weight: 800; color: var(--text-muted);">
                        ⚙️ Tùy chọn nâng cao (Nhập tên SP / Dán review thủ công / Tuổi shop nếu biết)
                    </summary>
                    <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 10px; margin-top: 10px; margin-bottom: 10px;">
                        <div class="form-group" style="margin: 0;">
                            <label style="font-size: 11.5px; font-weight: 700;">🏷️ Tên sản phẩm (tự lấy từ link nếu để trống):</label>
                            <input type="text" id="inputReviewProduct" class="form-input" placeholder="Để trống để tool tự nhận diện...">
                        </div>
                        <div style="display: flex; gap: 10px; align-items: flex-end;">
                            <div class="form-group" style="margin: 0; flex: 1;">
                                <label style="font-size: 11.5px; font-weight: 700;">⏳ Tuổi shop (để trống nếu không biết):</label>
                                <input type="number" id="inputShopAge" class="form-input" value="" min="0" max="240" placeholder="Không rõ (tự tính 50%)">
                            </div>
                            <label style="display: flex; align-items: center; gap: 6px; font-size: 12px; font-weight: 700; padding-bottom: 10px; cursor: pointer; white-space: nowrap;">
                                <input type="checkbox" id="chkShopMall" style="width: 16px; height: 16px;"> 🏪 Shop Mall
                            </label>
                        </div>
                    </div>
                    <div class="form-group" style="margin: 0;">
                        <label style="font-size: 11.5px; font-weight: 700; display: block; margin-bottom: 5px;">
                            📝 Dán danh sách đánh giá thủ công (tùy chọn — 1 dòng/review, CSV hoặc JSON):
                        </label>
                        <textarea id="inputReviewRaw" class="form-input" rows="5" style="font-family: inherit; resize: vertical; line-height: 1.5;" placeholder="Để trống nếu bạn muốn tool tự cào từ link ở trên..."></textarea>
                    </div>
                </details>
            </div>

            <!-- KẾT QUẢ CHẤM ĐIỂM TỨC THÌ -->
            <div id="reviewResultBox" class="control-card" style="display: none; margin-bottom: 16px;"></div>

            <!-- LỊCH SỬ SOI REVIEW (SQLITE) -->
            <div class="control-card">
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; flex-wrap: wrap; gap: 8px;">
                    <span style="font-weight: 800; font-size: 13.5px; color: var(--text-main);">📚 LỊCH SỬ SOI REVIEW ĐÃ LƯU (SQLITE)</span>
                    <button class="btn btn-secondary" onclick="loadReviewHistory()" style="font-size: 11.5px; padding: 5px 12px; width: auto; font-weight: 700;">🔄 Làm Mới</button>
                </div>
                <div id="reviewHistoryList" style="display: flex; flex-direction: column; gap: 10px;">
                    <div style="font-size: 12.5px; color: var(--text-muted);">Chưa có bản soi review nào. Hãy dán link Shopee/TikTok Shop hoặc bấm "Nạp Dữ Liệu Mẫu Thử Ngay"!</div>
                </div>
            </div>
        </div>

        <!-- TAB 5: NGHIÊN CỨU TỪ KHÓA SẢN PHẨM THUỐC SỈ (PRO UI • THUOCSI.VN TPCN) -->
        <div id="tab-thuocsi" class="tab-pane">
            <input type="hidden" id="tsInputCategoryUrl" value="https://thuocsi.vn/products?tag=VDCL">
            <input type="hidden" id="tsFilterVerdict" value="all">

            <!-- 1. DẢI KPI TỔNG QUAN -->
            <div class="ts-kpi-grid">
                <div class="ts-kpi-card">
                    <div class="ts-kpi-label"><span>Đã Quét (Không Trùng)</span><span>📦</span></div>
                    <div id="tsScanned" class="ts-kpi-val">0</div>
                </div>
                <div class="ts-kpi-card accent-green">
                    <div class="ts-kpi-label"><span>🟢 Nên Bán Ngay</span><span>💰</span></div>
                    <div id="tsShouldSell" class="ts-kpi-val" style="color: #10b981;">0</div>
                </div>
                <div class="ts-kpi-card accent-amber">
                    <div class="ts-kpi-label"><span>🟡 Cân Nhắc</span><span>⚖️</span></div>
                    <div id="tsConsider" class="ts-kpi-val" style="color: #f59e0b;">0</div>
                </div>
                <div class="ts-kpi-card accent-red">
                    <div class="ts-kpi-label"><span>🔴 Bỏ Qua</span><span>⛔</span></div>
                    <div id="tsSkip" class="ts-kpi-val" style="color: #ef4444;">0</div>
                </div>
                <div class="ts-kpi-card accent-blue">
                    <div class="ts-kpi-label"><span>Trang Đang Quét</span><span>📄</span></div>
                    <div id="tsPage" class="ts-kpi-val" style="color: var(--accent-blue);">#1</div>
                </div>
            </div>

            <!-- 2. THANH ĐIỀU KHIỂN GỌN GÀNG -->
            <div class="control-card" style="margin-bottom: 14px; padding: 14px 18px;">
                <!-- Thanh tiến độ danh mục + trạng thái tài khoản -->
                <div class="ts-progress-wrap">
                    <div style="font-size: 12.5px; font-weight: 800; color: var(--text-main);">
                        💊 Thực Phẩm Chức Năng (<a href="https://thuocsi.vn/products?tag=VDCL" target="_blank" style="color: var(--accent-blue); text-decoration: none;">Thuốc Sỉ ↗</a>)
                    </div>
                    <div class="ts-progress-bar-bg">
                        <div id="tsProgressBarFill" class="ts-progress-bar-fill"></div>
                    </div>
                    <span id="tsCatalogBadge" style="font-size: 11.5px; font-weight: 700; color: var(--text-muted);">Kho: 7.427 SP</span>
                    <span id="tsAuthStatus" style="font-size: 11px; padding: 3px 10px; border-radius: 99px; background: rgba(16,185,129,0.12); color: var(--primary); font-weight: 700;">🔐 Đang kiểm tra...</span>
                    <button class="ts-action-btn" onclick="toggleThuocsiLoginBox()">🔑 Tài khoản</button>
                </div>

                <!-- Form đăng nhập ẩn gọn -->
                <div id="tsLoginBox" style="display: none; background: var(--bg-input); border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; margin-bottom: 12px;">
                    <div style="font-size: 12px; font-weight: 800; color: var(--primary); margin-bottom: 8px;">🔐 ĐĂNG NHẬP THUOCSI.VN (Tự động login lại khi hết phiên)</div>
                    <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 10px; align-items: end;">
                        <div class="form-group" style="margin: 0;">
                            <label style="font-size: 11.5px; font-weight: 700;">Số điện thoại:</label>
                            <input type="text" id="tsInputUser" class="form-input" placeholder="0333630635">
                        </div>
                        <div class="form-group" style="margin: 0;">
                            <label style="font-size: 11.5px; font-weight: 700;">Mật khẩu:</label>
                            <input type="password" id="tsInputPass" class="form-input" placeholder="Nhập mật khẩu Thuốc Sỉ">
                        </div>
                        <button id="btnTsLogin" class="btn btn-primary" onclick="loginThuocsiNow()" style="font-weight: 800;">🔑 Đăng Nhập & Lưu</button>
                    </div>
                </div>

                <!-- Hàng thao tác chính 1 dòng duy nhất -->
                <div style="display: flex; gap: 10px; flex-wrap: wrap; align-items: center;">
                    <select id="tsSelectBatchSize" class="form-input form-select-styled" style="width: 240px; flex: 0 0 240px; font-weight: 700;">
                        <option value="10">📦 Bốc 10 SP mới (~15s)</option>
                        <option value="20" selected>📦 Bốc 20 SP mới (~30s)</option>
                        <option value="30">📦 Bốc 30 SP mới (~45s)</option>
                        <option value="50">📦 Bốc 50 SP mới (~75s)</option>
                        <option value="100">📦 Bốc 100 SP mới (Quét sâu)</option>
                    </select>
                    <button id="btnStartThuocsi" class="btn btn-primary" onclick="startThuocsiBatchScan()" style="width: auto; padding: 9px 20px; font-weight: 800;">
                        🚀 BỐC & NGHIÊN CỨU ĐỢT TIẾP THEO
                    </button>
                    <button class="btn btn-secondary" onclick="exportThuocsiCsvNow()" style="width: auto; font-weight: 700; color: var(--primary); border-color: rgba(16,185,129,0.4);">
                        📥 Xuất Excel/CSV
                    </button>
                    <button class="btn btn-secondary" onclick="copyThuocsiMcpCmd(this)" style="width: auto; font-weight: 700; color: var(--accent-blue); border-color: rgba(56,189,248,0.4);">
                        🤖 Copy Lệnh AI (MCP)
                    </button>
                    <label title="Tốn 1 credit Serper/SP để lấy thêm đối thủ Google. Nên bỏ tick khi quét số lượng lớn." style="display: flex; align-items: center; gap: 5px; font-size: 11.5px; color: var(--text-muted); font-weight: 600; cursor: pointer;">
                        <input type="checkbox" id="tsChkSerper" style="width: 14px; height: 14px;"> + Serper SERP
                    </label>
                    <div style="margin-left: auto; display: flex; gap: 6px; align-items: center;">
                        <button id="btnTsToggleLog" class="ts-action-btn" onclick="toggleThuocsiLog()" style="display: none;">📜 Nhật ký</button>
                        <button class="ts-action-btn" onclick="resetThuocsiCategoryNow()" style="color: var(--danger); border-color: rgba(239,68,68,0.35);">🗑️ Reset</button>
                    </div>
                </div>

                <!-- Log realtime tự thu gọn sau khi quét xong -->
                <div id="tsLiveLogBox" style="display: none; margin-top: 10px; padding: 10px 12px; border-radius: 8px; background: var(--bg-input); border: 1px solid var(--border); font-family: Consolas, monospace; font-size: 11.5px; max-height: 135px; overflow-y: auto; white-space: pre-wrap; color: var(--text-main);"></div>
            </div>

            <!-- 3. BẢNG KẾT QUẢ CHUYÊN NGHIỆP (DỄ SO SÁNH & QUYẾT ĐỊNH ĐĂNG BÁN) -->
            <div class="control-card" style="padding: 14px 18px;">
                <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; margin-bottom: 12px;">
                    <div class="ts-pill-bar">
                        <button class="ts-filter-pill active" data-verdict="all" onclick="setThuocsiVerdictFilter('all', this)">Tất cả (<span id="tsPillAll">0</span>)</button>
                        <button class="ts-filter-pill" data-verdict="NÊN BÁN" onclick="setThuocsiVerdictFilter('NÊN BÁN', this)">🟢 Nên Bán (<span id="tsPillSell">0</span>)</button>
                        <button class="ts-filter-pill" data-verdict="CÂN NHẮC" onclick="setThuocsiVerdictFilter('CÂN NHẮC', this)">🟡 Cân Nhắc (<span id="tsPillConsider">0</span>)</button>
                        <button class="ts-filter-pill" data-verdict="BỎ QUA" onclick="setThuocsiVerdictFilter('BỎ QUA', this)">🔴 Bỏ Qua (<span id="tsPillSkip">0</span>)</button>
                        <button class="ts-filter-pill" data-verdict="selected" onclick="setThuocsiVerdictFilter('selected', this)">⭐ Đã Chọn (<span id="tsPillSelected">0</span>)</button>
                    </div>
                    <div style="display: flex; gap: 8px; align-items: center; flex-wrap: wrap;">
                        <select id="tsSortBy" class="form-input" onchange="loadThuocsiResults(1)" style="width: auto; padding: 6px 10px; font-size: 12px; font-weight: 700;">
                            <option value="score_desc">⬇️ Điểm cao nhất trước</option>
                            <option value="newest">🕒 Mới quét nhất trước</option>
                            <option value="suggest_desc">🔥 Gợi ý Google nhiều nhất</option>
                        </select>
                        <input type="text" id="tsSearchInput" class="form-input" oninput="loadThuocsiResults(1)" placeholder="🔍 Tìm tên gốc, từ khóa, NCC..." style="width: 220px; padding: 6px 10px; font-size: 12px;">
                        <button class="ts-action-btn" onclick="loadThuocsiResults()">🔄 Làm mới</button>
                    </div>
                </div>

                <div class="ts-table-wrap">
                    <table class="ts-table">
                        <thead>
                            <tr>
                                <th style="width: 136px;">Kết luận</th>
                                <th style="min-width: 280px;">Sản phẩm gốc Thuốc Sỉ</th>
                                <th style="min-width: 190px;">Từ khóa & Nhu cầu</th>
                                <th style="min-width: 260px;">Đánh giá & Gợi ý khách hay tìm</th>
                                <th style="width: 122px; text-align: right;">Thao tác</th>
                            </tr>
                        </thead>
                        <tbody id="tsResultsContainer">
                            <tr><td colspan="5" style="text-align:center; padding: 28px; color: var(--text-muted);">Chưa có sản phẩm nào. Bấm <b>🚀 BỐC & NGHIÊN CỨU ĐỢT TIẾP THEO</b> để bắt đầu!</td></tr>
                        </tbody>
                    </table>
                </div>

                <!-- THANH PHÂN TRANG UI (50 SP / TRANG — HỖ TRỢ FULL 7.427 SP) -->
                <div id="tsPaginationBar" style="display: flex; justify-content: space-between; align-items: center; margin-top: 10px; flex-wrap: wrap; gap: 8px; font-size: 12px; color: var(--text-muted);">
                    <span id="tsPageInfo">Hiển thị 0 / 0 sản phẩm</span>
                    <div style="display: flex; gap: 6px; align-items: center;">
                        <button id="btnTsPrevPage" class="ts-action-btn" onclick="changeThuocsiPage(-1)">◀ Trang trước</button>
                        <span id="tsPageNumBadge" style="font-weight: 800; color: var(--text-main); padding: 0 6px;">Trang 1 / 1</span>
                        <button id="btnTsNextPage" class="ts-action-btn" onclick="changeThuocsiPage(1)">Trang sau ▶</button>
                    </div>
                </div>
            </div>
        </div>

        <div id="tab-settings" class="tab-pane">
            <div class="settings-card">
                <div style="display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid var(--border); padding-bottom: 12px;">
                    <div>
                        <h3 style="color: var(--primary); font-size: 17px; font-weight: 800; margin: 0;">⚙️ CẤU HÌNH PIPELINE & KẾT NỐI</h3>
                        <p style="font-size: 12.5px; color: var(--text-muted); margin: 4px 0 0 0;">Tầng 1 cào dữ liệu miễn phí 100%, Tầng 2 dùng Serper.dev và Tầng 3 phân tích qua Antigravity IDE (0đ API Key).</p>
                    </div>
                    <span style="font-size: 11.5px; background: rgba(16, 185, 129, 0.12); color: var(--primary); padding: 5px 12px; border-radius: 20px; border: 1px solid rgba(16, 185, 129, 0.3); font-weight: 700;">
                        🛡️ Local Persistent Storage
                    </span>
                </div>

                <!-- LƯỚI 2 CỘT CÂN ĐỐI CHO SERPER & ANTIGRAVITY IDE -->
                <div class="settings-grid">
                    <!-- CỘT 1: SERPER.DEV -->
                    <div class="settings-api-card">
                        <div class="api-card-header">
                            <span class="api-card-title" style="color: #9333ea;">🔎 SERPER.DEV API (TẦNG 2)</span>
                            <button id="btnTestSerper" class="btn btn-secondary" style="font-size: 11px; padding: 4px 10px; color: #9333ea; border-color: rgba(147, 51, 234, 0.4);" onclick="testSerperKey()">⚡ Test Serper</button>
                        </div>
                        <div class="api-card-hint">Trích xuất Top 5 SERP Google thực tế, thẩm định đối thủ thị trường và đào sâu Related Queries phục vụ phân tích chuyên sâu.</div>
                        <div class="form-group">
                            <label style="font-size: 12px;">Serper.dev API Key:</label>
                            <input type="text" id="inputSerperKey" class="form-input" placeholder="Nhập Serper.dev API Key của bạn...">
                        </div>
                        <div style="font-size: 11px; color: var(--text-muted); margin-top: auto; padding-top: 10px; border-top: 1px dashed var(--border);">
                            💡 Đăng ký nhận <b>2.500 lượt tìm kiếm miễn phí</b> tại website <a href="https://serper.dev" target="_blank" style="color: var(--primary); text-decoration: none;">serper.dev</a>
                        </div>
                    </div>

                    <!-- CỘT 2: ANTIGRAVITY IDE (0Đ API KEY) -->
                    <div class="settings-api-card">
                        <div class="api-card-header">
                            <span class="api-card-title" style="color: var(--accent-blue);">🤖 ANTIGRAVITY IDE AI (TẦNG 3)</span>
                            <span style="font-size: 11px; padding: 3px 10px; border-radius: 20px; background: rgba(16, 185, 129, 0.15); color: var(--primary); font-weight: 700;">0đ API Key</span>
                        </div>
                        <div class="api-card-hint">Không cần Gemini API Key! Tool tự gom từ khóa + SERP vào hàng đợi SQLite để bạn gửi sang khung chat Antigravity IDE phân tích trực tiếp.</div>
                        <div class="form-group">
                            <label style="font-size: 12px; font-weight: 700; color: var(--accent-blue);">Chế độ Phân Tích Tầng 3:</label>
                            <select id="selectAiMode" class="form-input">
                                <option value="antigravity_queue" selected>🤖 Hàng đợi Antigravity IDE (0đ API Key - Khuyên dùng)</option>
                                <option value="heuristic_auto">⚡ Heuristic Tự Động (Chấm điểm nhanh không cần chat)</option>
                            </select>
                        </div>
                        <div style="background: rgba(56, 189, 248, 0.08); border: 1px dashed rgba(56, 189, 248, 0.35); border-radius: 8px; padding: 10px 12px; font-size: 12px; color: var(--text-main); line-height: 1.5;">
                            <b>Quy trình 2 bước:</b><br>
                            1. Bấm quét ở Tab <b>Trending</b> hoặc <b>Từ Khóa</b>.<br>
                            2. Copy lệnh <code style="color: var(--primary); font-weight: 800;">phân tích từ khóa mới</code> dán vào khung chat Antigravity IDE.
                        </div>
                    </div>
                </div>

                <!-- KHỐI MCP ENDPOINT 1-CLICK (KẾT NỐI TỪ MỌI MÁY ANTIGRAVITY) -->
                <div style="background: linear-gradient(135deg, rgba(16, 185, 129, 0.08), rgba(56, 189, 248, 0.08)); border: 1.5px solid rgba(16, 185, 129, 0.35); border-radius: 12px; padding: 14px 20px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;">
                    <div style="flex: 1; min-width: 260px;">
                        <div style="display: flex; align-items: center; gap: 8px;">
                            <span style="font-size: 13px; font-weight: 800; color: var(--primary);">🔌 MCP ENDPOINT CAO CẤP (KẾT NỐI MỌI MÁY ANTIGRAVITY)</span>
                            <span style="font-size: 10.5px; padding: 2px 8px; border-radius: 12px; background: rgba(16, 185, 129, 0.18); color: var(--primary); font-weight: 700;">Streamable HTTP</span>
                        </div>
                        <div style="font-size: 12px; color: var(--text-muted); margin-top: 4px;">
                            Endpoint: <code id="mcpEndpointUrl" style="color: var(--accent-blue); font-weight: 700;">http://192.168.1.67:8080/mcp</code> — Bất kỳ máy nào tải file .bat bấm đúp 1 phát là kết nối ngay (y hệt Notion MCP).
                        </div>
                    </div>
                    <div style="display: flex; gap: 8px; flex-wrap: wrap;">
                        <a href="/api/download-mcp-installer" download="Ket_Noi_Antigravity.bat" class="btn btn-primary" style="text-decoration: none; background: linear-gradient(135deg, #10b981 0%, #059669 100%); font-weight: 800;">
                            ⚡ Tải File 1-Click Kết Nối (.bat)
                        </a>
                        <button class="btn btn-secondary" onclick="copyMcpConfigJson()" style="font-weight: 700;">
                            📋 Copy JSON Cấu Hình
                        </button>
                    </div>
                </div>

                <!-- KHỐI DƯỚI: VỊ TRÍ DB & CÁC NÚT THAO TÁC -->
                <div style="display: flex; justify-content: space-between; align-items: center; background: var(--bg-input); border: 1px solid var(--border); border-radius: 12px; padding: 14px 20px; flex-wrap: wrap; gap: 12px;">
                    <div>
                        <div style="font-size: 12px; font-weight: 700; color: var(--text-main);">📁 Lưu trữ Dữ liệu SQLite Cục bộ:</div>
                        <div class="form-hint" id="dbPathHint" style="font-size: 11.5px; color: var(--text-muted); margin-top: 2px;">Vị trí SQLite: product_opportunities.db</div>
                    </div>
                    <div style="display: flex; gap: 10px; flex-wrap: wrap;">
                        <button id="btnSaveSettings" class="btn btn-primary" onclick="saveSettings()">💾 Lưu Cài Đặt (Vĩnh Viễn)</button>
                        <button class="btn btn-secondary" onclick="openDatabaseFolder()">📂 Mở Thư Mục Báo Cáo / DB</button>
                        <button class="btn btn-secondary" style="color: var(--danger); border-color: rgba(239, 68, 68, 0.3);" onclick="resetDatabase()">🗑️ Xóa Trắng Toàn Bộ DB</button>
                    </div>
                </div>
            </div>
        </div>
    </div>

        <!-- MODAL QUẢN LÝ CHỦ ĐỀ & NGÀNH HÀNG -->
    <div id="modalTopicManager" class="modal-overlay">
        <div class="modal-card" style="max-width: 680px; max-height: 88vh; overflow-y: auto;">
            <div class="modal-header">
                <div class="modal-title">
                    <span>📁</span>
                    <span>QUẢN LÝ NGÀNH HÀNG & CHỦ ĐỀ NGHIÊN CỨU</span>
                </div>
                <button class="modal-close-btn" onclick="closeTopicManagerModal()">✕</button>
            </div>

            <!-- Thanh công cụ -->
            <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;">
                <span style="font-size: 12.5px; font-weight: 700; color: var(--text-main);">Danh sách chủ đề nghiên cứu:</span>
                <button class="btn btn-primary" onclick="showNewTopicForm()" style="font-size: 11.5px; padding: 5px 12px; min-height: 32px; width: auto; font-weight: 800;">
                    ➕ Thêm Chủ Đề Mới
                </button>
            </div>

            <!-- Danh sách chủ đề -->
            <div id="topicListContainer" style="display: flex; flex-direction: column; gap: 8px; max-height: 260px; overflow-y: auto; padding-right: 4px;">
                <!-- Rendered by JS -->
            </div>

            <!-- Form Thêm / Chỉnh Sửa Chủ Đề -->
            <div id="topicFormCard" style="display: none; background: var(--bg-input); border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px;">
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px;">
                    <h4 id="topicFormTitle" style="color: var(--primary); font-size: 13.5px; font-weight: 800; margin: 0;">
                        ➕ Thêm Chủ Đề Mới
                    </h4>
                    <button class="btn btn-secondary" onclick="hideTopicForm()" style="font-size: 11px; padding: 2px 8px; min-height: 24px; width: auto;">Đóng</button>
                </div>
                <input type="hidden" id="editTopicId" value="">
                
                <div class="form-group" style="margin-bottom: 8px;">
                    <label style="font-size: 12px; font-weight: 700;">Tên Ngành Hàng / Chủ Đề: <span style="color: var(--danger);">*</span></label>
                    <input type="text" id="inputTopicName" class="form-input" placeholder="Ví dụ: Thời Trang & Phụ Kiện Nữ, Đồ Gia Dụng Nhà Bếp...">
                </div>

                <div class="form-group" style="margin-bottom: 8px;">
                    <label style="font-size: 12px; font-weight: 700;">Mô tả ngắn ngành hàng:</label>
                    <input type="text" id="inputTopicDesc" class="form-input" placeholder="Ví dụ: Quần áo, váy đầm, túi xách, giày dép hot trend...">
                </div>

                <div class="form-group" style="margin-bottom: 8px;">
                    <label style="font-size: 12px; font-weight: 700;">
                        🌱 Từ khóa hạt giống (Seed Keywords - Dùng cho Tầng 1 Google Trends & Matrix):
                    </label>
                    <textarea id="inputTopicSeeds" class="form-input" rows="3" style="resize: vertical; font-size: 12px; line-height: 1.4;" placeholder="Nhập từ khóa hạt giống phân tách bằng dấu phẩy. Ví dụ: váy hoa nhí, áo blazer nữ, túi kẹp nách, đầm dạ hội, chân váy xếp ly, giày cao gót..."></textarea>
                    <span style="font-size: 11px; color: var(--text-muted); line-height: 1.3;">Hệ thống sẽ lấy danh sách này để cào hàng trăm từ khóa phái sinh từ Google Trends VN và Suggest Matrix.</span>
                </div>

                <div class="form-group" style="margin-bottom: 12px;">
                    <label style="font-size: 12px; font-weight: 700;">
                        🎯 Từ khóa nhận diện / Lọc ngành hàng Tầng 2 (Filtering Keywords):
                    </label>
                    <textarea id="inputTopicFilterKw" class="form-input" rows="2" style="resize: vertical; font-size: 12px; line-height: 1.4;" placeholder="Ví dụ: váy, áo, đầm, túi, giày, dép, quần, phụ kiện, thời trang... (Nếu để trống hệ thống tự động lọc theo hạt giống)"></textarea>
                </div>

                <div style="display: flex; gap: 8px; justify-content: flex-end;">
                    <button class="btn btn-secondary" onclick="hideTopicForm()" style="width: auto; min-height: 34px; padding: 5px 12px;">Hủy</button>
                    <button id="btnSaveTopic" class="btn btn-primary" onclick="submitTopicForm()" style="width: auto; min-height: 34px; padding: 5px 16px; font-weight: 800;">
                        💾 Lưu Chủ Đề
                    </button>
                </div>
            </div>

            <div class="modal-actions" style="margin-top: 4px;">
                <button class="btn btn-secondary" onclick="closeTopicManagerModal()">Đóng Cửa Sổ</button>
            </div>
        </div>
    </div>

    <!-- Export Success Modal -->
    <div id="exportModal" class="modal-overlay">
        <div class="modal-card">
            <div class="modal-header">
                <div class="modal-title">
                    <span>✅</span>
                    <span>XUẤT BÁO CÁO THÀNH CÔNG!</span>
                </div>
                <button class="modal-close-btn" onclick="closeExportModal()">✕</button>
            </div>
            
            <p style="font-size: 13px; color: var(--text-muted);">Dữ liệu cơ hội từ khóa đã được xuất đầy đủ ra file CSV chuẩn UTF-8 BOM (tương thích 100% với Excel).</p>
            
            <div class="modal-path-box">
                <span class="path-label">📁 Thư mục lưu trữ:</span>
                <span id="exportFolderText" class="path-text">...</span>
            </div>

            <div class="modal-path-box">
                <span class="path-label">📄 Tên file đã xuất:</span>
                <span id="exportFileText" class="path-text" style="color: var(--primary); font-weight: 700;">...</span>
            </div>

            <div class="modal-actions">
                <button class="btn btn-secondary" onclick="closeExportModal()">Đóng</button>
                <button class="btn btn-secondary" onclick="openExportFolder()">📂 Mở Thư Mục</button>
                <button class="btn btn-primary" onclick="openExportedFile()">📊 Mở File Excel Ngay</button>
            </div>
        </div>
    </div>

    <!-- Antigravity Queue Modal (Popup thông báo to & copy lệnh gửi vào Chat IDE) -->
    <div id="antigravityQueueModal" class="modal-overlay">
        <div class="modal-card" style="max-width: 540px; border: 2px solid rgba(56, 189, 248, 0.55); box-shadow: 0 20px 50px rgba(0, 0, 0, 0.45);">
            <div class="modal-header">
                <div class="modal-title" style="color: var(--accent-blue); font-size: 18px;">
                    <span style="font-size: 24px;">🤖</span>
                    <span>ĐÃ GOM XONG TỪ KHÓA CHỜ PHÂN TÍCH!</span>
                </div>
                <button class="modal-close-btn" onclick="closeAntigravityQueueModal()">✕</button>
            </div>
            
            <div style="background: rgba(56, 189, 248, 0.12); border: 1px solid rgba(56, 189, 248, 0.35); border-radius: 10px; padding: 14px 16px; margin-bottom: 14px;">
                <div style="font-size: 14.5px; font-weight: 800; color: var(--text-main);">
                    📥 Hiện có <span id="modalPendingCount" style="color: var(--accent-gold); font-size: 18px;">0</span> từ khóa + dữ liệu SERP Google sẵn sàng trong hàng đợi!
                </div>
                <div style="font-size: 13px; color: var(--text-muted); margin-top: 6px; line-height: 1.5;">
                    Để phân tích miễn phí (<b>0đ API Key</b>), hãy copy đoạn lệnh bên dưới và dán vào <b>khung chat Antigravity IDE</b>:
                </div>
            </div>

            <div style="background: var(--bg-input); border: 2px dashed var(--primary); border-radius: 10px; padding: 14px 16px; display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 16px;">
                <code id="antigravityCmdBox" style="font-size: 16px; font-weight: 800; color: var(--primary); letter-spacing: 0.3px;">phân tích từ khóa mới</code>
                <button id="btnCopyModalCmd" class="btn btn-primary" style="padding: 8px 16px; font-size: 13px; font-weight: 800; flex-shrink: 0;" onclick="copyAntigravityCommand(true)">📋 Copy Lệnh</button>
            </div>

            <div class="modal-actions" style="justify-content: space-between;">
                <button class="btn btn-secondary" onclick="closeAntigravityQueueModal()">Để Sau</button>
                <button class="btn btn-primary" style="background: linear-gradient(135deg, #0ea5e9 0%, #2563eb 100%); font-weight: 800;" onclick="copyAntigravityCommand(true); closeAntigravityQueueModal();">✅ Copy Lệnh & Chuyển Qua Chat IDE</button>
            </div>
        </div>
    </div>

    <script>
        let isRunning = false;
        let activeSessionId = 'all';
        let latestExportedPath = '';
        let latestExportedFolder = '';
        let logPollTimer = null;

        function isApiReady() {
            return !!(window.pywebview && window.pywebview.api && (
                typeof window.pywebview.api.save_settings === 'function' ||
                typeof window.pywebview.api.get_settings === 'function'
            ));
        }

        let currentOpportunitiesList = [];

        function copyToClipboard(text, successMsg) {
            try {
                if (navigator.clipboard && window.isSecureContext) {
                    navigator.clipboard.writeText(text).then(() => {
                        alert('✅ ' + successMsg);
                    }).catch(() => fallbackCopy(text, successMsg));
                } else {
                    fallbackCopy(text, successMsg);
                }
            } catch (e) {
                fallbackCopy(text, successMsg);
            }
        }

        function fallbackCopy(text, successMsg) {
            const ta = document.createElement('textarea');
            ta.value = text;
            ta.style.position = 'fixed';
            ta.style.left = '-9999px';
            document.body.appendChild(ta);
            ta.focus();
            ta.select();
            try {
                document.execCommand('copy');
                alert('✅ ' + successMsg);
            } catch (e) {
                alert('Lỗi sao chép: ' + e);
            }
            document.body.removeChild(ta);
        }

        function copyAllOpportunitiesText() {
            if (!currentOpportunitiesList || currentOpportunitiesList.length === 0) {
                alert('Chưa có cơ hội nào trong danh sách để sao chép!');
                return;
            }
            let text = `=== BÁO CÁO CƠ HỘI SẢN PHẨM DƯỢC MỸ PHẨM & DA LIỄU ===\n`;
            text += `Tổng số cơ hội: ${currentOpportunitiesList.length}\n`;
            text += `Thời gian xuất: ${new Date().toLocaleString('vi-VN')}\n`;
            text += `====================================================\n\n`;

            currentOpportunitiesList.forEach((it, idx) => {
                text += `[#${idx + 1}] SẢN PHẨM: ${it.entity_name || 'Chưa rõ tên'} (Điểm: ${it.opportunity_score.toFixed(1)}/10)\n`;
                text += `- Từ khóa: "${it.keyword}"\n`;
                if (it.search_volume) {
                    text += `- Lượt tìm kiếm (Vol): ${Number(it.search_volume).toLocaleString('vi-VN')}/tháng\n`;
                }
                text += `- Phân loại: ${it.category} | Ý định: ${it.search_intent}\n`;
                if (it.topic) text += `- Đợt quét: ${it.topic}\n`;
                text += `- Tóm tắt & Góc USP: ${it.ai_summary}\n`;
                text += `----------------------------------------------------\n\n`;
            });

            copyToClipboard(text, `Đã sao chép toàn bộ ${currentOpportunitiesList.length} cơ hội sản phẩm dạng TXT vào Clipboard!`);
        }

        function copySingleCardText(idx) {
            if (!currentOpportunitiesList || !currentOpportunitiesList[idx]) return;
            const it = currentOpportunitiesList[idx];
            let text = `SẢN PHẨM: ${it.entity_name || 'Chưa rõ tên'} (Điểm: ${it.opportunity_score.toFixed(1)}/10)\n`;
            text += `- Từ khóa: "${it.keyword}"\n`;
            if (it.search_volume) {
                text += `- Lượt tìm kiếm (Vol): ${Number(it.search_volume).toLocaleString('vi-VN')}/tháng\n`;
            }
            text += `- Phân loại: ${it.category} | Ý định: ${it.search_intent}\n`;
            text += `- Tóm tắt & Góc USP: ${it.ai_summary}\n`;

            copyToClipboard(text, `Đã sao chép cơ hội "${it.entity_name}" vào Clipboard!`);
        }

        // Chuyển đổi giao diện Sáng / Tối
        function toggleTheme() {
            const root = document.documentElement;
            const currentTheme = root.getAttribute('data-theme') || 'dark';
            const newTheme = currentTheme === 'dark' ? 'light' : 'dark';
            
            root.setAttribute('data-theme', newTheme);
            localStorage.setItem('derm_theme', newTheme);

            const icon = document.getElementById('themeIcon');
            const text = document.getElementById('themeText');
            if (newTheme === 'dark') {
                icon.innerText = '☀️';
                text.innerText = 'Giao diện Sáng';
            } else {
                icon.innerText = '🌙';
                text.innerText = 'Giao diện Tối';
            }
        }

        (function initTheme() {
            const saved = localStorage.getItem('derm_theme') || 'dark';
            document.documentElement.setAttribute('data-theme', saved);
            window.addEventListener('DOMContentLoaded', () => {
                const icon = document.getElementById('themeIcon');
                const text = document.getElementById('themeText');
                if (saved === 'dark') {
                    if (icon) icon.innerText = '☀️';
                    if (text) text.innerText = 'Giao diện Sáng';
                } else {
                    if (icon) icon.innerText = '🌙';
                    if (text) text.innerText = 'Giao diện Tối';
                }
            });
        })();

        // CHUYỂN TAB TRỰC TIẾP QUA ID - 100% KHÔNG BAO GIỜ BỊ ĐỨNG
        function switchTab(tabId) {
            try {
                document.querySelectorAll('.nav-btn').forEach(btn => btn.classList.remove('active'));
                document.querySelectorAll('.tab-pane').forEach(pane => pane.classList.remove('active'));
                
                const activeBtn = document.getElementById('nav-btn-' + tabId);
                if (activeBtn) activeBtn.classList.add('active');
                
                const targetPane = document.getElementById('tab-' + tabId);
                if (targetPane) targetPane.classList.add('active');

                if (tabId === 'dashboard') {
                    refreshStats();
                } else if (tabId === 'database') {
                    loadTopics().then(() => loadOpportunities()).catch(err => console.error(err));
                } else if (tabId === 'review') {
                    loadReviewHistory();
                } else if (tabId === 'thuocsi') {
                    initThuocsiTab();
                }
            } catch (err) {
                console.error('Error switching tab:', err);
            }
        }

        function getTimeStr() {
            const d = new Date();
            return d.toTimeString().split(' ')[0];
        }

        // PARSER & FORMATTER: BIẾN CONSOLE RAW TEXT THÀNH GIAO DIỆN HTML ĐẸP MẮT
        function appendLog(rawText) {
            try {
                if (!rawText || typeof rawText !== 'string' || !rawText.trim()) return;
                const el = document.getElementById('consoleBody');
                if (!el) return;
                const lines = rawText.split('\n');

                lines.forEach(line => {
                    const trimmed = line.trim();
                    if (!trimmed) return;

                    const time = getTimeStr();

                    // 1. Phân tầng Pipeline Banners
                    if (trimmed.includes('[TẦNG 1')) {
                        el.insertAdjacentHTML('beforeend', `
                            <div class="log-phase-banner t1">
                                <span class="phase-tag">TẦNG 1</span>
                                <span class="phase-title">🔥 DATA INGESTION: THU THẬP TỪ KHÓA THÔ TỪ GOOGLE TRENDS VN</span>
                            </div>
                        `);
                        return;
                    }
                    if (trimmed.includes('[TẦNG 2')) {
                        el.insertAdjacentHTML('beforeend', `
                            <div class="log-phase-banner t2">
                                <span class="phase-tag">TẦNG 2</span>
                                <span class="phase-title">🔎 SERPER AUDIT: THẨM ĐỊNH & LỌC TỪ KHÓA THEO CHỦ ĐỀ MỤC TIÊU</span>
                            </div>
                        `);
                        return;
                    }
                    if (trimmed.includes('[TẦNG 3 - AI INTELLIGENCE]')) {
                        el.insertAdjacentHTML('beforeend', `
                            <div class="log-phase-banner t3">
                                <span class="phase-tag">TẦNG 3</span>
                                <span class="phase-title">🤖 AI INTELLIGENCE: GEMINI FLASH PHÂN TÍCH BÓC TÁCH CƠ HỘI</span>
                            </div>
                        `);
                        return;
                    }
                    if (trimmed.includes('HOÀN TẤT TOÀN BỘ PIPELINE 4 TẦNG THÀNH CÔNG')) {
                        const pBar = document.getElementById('trendProgressBar');
                        const pText = document.getElementById('trendProgressText');
                        const pPct = document.getElementById('trendProgressPercent');
                        if (pBar) pBar.style.width = '100%';
                        if (pPct) pPct.innerText = '100%';
                        if (pText) pText.innerText = '🎉 Hoàn tất toàn bộ 4 tầng! Đã cất cơ hội vào kho SQLite.';
                        el.insertAdjacentHTML('beforeend', `
                            <div class="log-phase-banner done">
                                <span class="phase-tag">HOÀN TẤT</span>
                                <span class="phase-title">🎉 TOÀN BỘ PIPELINE 4 TẦNG ĐÃ XONG! CÁC CƠ HỘI MỚI ĐÃ CẤT VÀO SQLITE</span>
                            </div>
                        `);
                        return;
                    }

                    // 2. Custom Prompt notification
                    if (trimmed.includes('[CUSTOM PROMPT]') || trimmed.includes('[PROMPT ĐỊNH HƯỚNG]') || trimmed.includes('[ĐỊNH HƯỚNG BỞI USER]')) {
                        const cleanP = trimmed.replace(/.*\[.*?\]:?/, '').replace(/["']/g, '').trim();
                        el.insertAdjacentHTML('beforeend', `
                            <div class="log-prompt-box">
                                <span>🎯</span>
                                <span><b>Định hướng chủ đề:</b> "${cleanP}"</span>
                            </div>
                        `);
                        return;
                    }

                    // 3. AI Opportunity Evaluated Row
                    const oppMatch = trimmed.match(/\[(\d+\/\d+)\]\s*'([^']+)'\s*->\s*Score:\s*([\d\.]+)\/10\s*\|\s*(.*?)\|\s*(.*)/);
                    if (oppMatch) {
                        const idx = oppMatch[1];
                        const kw = oppMatch[2];
                        const score = parseFloat(oppMatch[3]);
                        const sellText = oppMatch[4].trim();
                        const entity = oppMatch[5].trim();
                        const isSell = sellText.includes('BÁN ĐƯỢC');

                        const [cIdx, cTot] = idx.split('/').map(Number);
                        if (cTot > 0) {
                            const pct = Math.min(100, Math.round((cIdx / cTot) * 100));
                            const pBar = document.getElementById('trendProgressBar');
                            const pText = document.getElementById('trendProgressText');
                            const pPct = document.getElementById('trendProgressPercent');
                            if (pBar) pBar.style.width = pct + '%';
                            if (pPct) pPct.innerText = pct + '%';
                            if (pText) pText.innerText = `Đang phân tích cơ hội: ${cIdx} / ${cTot} từ khóa (${pct}%)`;
                        }

                        let scoreClass = 'orange';
                        if (score >= 8.0) scoreClass = 'green';
                        else if (score < 6.0) scoreClass = 'red';

                        el.insertAdjacentHTML('beforeend', `
                            <div class="log-opp-row">
                                <span class="log-idx">[#${idx}]</span>
                                <span class="log-kw">"${kw}"</span>
                                <span style="color: var(--text-dim);">➔</span>
                                <span class="log-score ${scoreClass}">⭐ ${score.toFixed(1)}/10</span>
                                <span class="log-sell-tag ${isSell ? 'sell-yes' : 'sell-no'}">${isSell ? '✓ BÁN ĐƯỢC' : '✗ KHÔNG BÁN'}</span>
                                <span class="log-entity" title="${entity}">${entity}</span>
                            </div>
                        `);
                        return;
                    }

                    // 4. Seed suggestions harvest row
                    const seedMatch = trimmed.match(/\[(\d+\/\d+)\]\s*Seed:\s*'([^']+)'\s*->\s*Thu được\s*(\d+)\s*gợi ý\s*\((\d+)\s*mới\)/);
                    if (seedMatch) {
                        el.insertAdjacentHTML('beforeend', `
                            <div class="log-seed-row">
                                <span class="seed-idx">[Seed ${seedMatch[1]}]</span>
                                <span class="seed-text">"${seedMatch[2]}"</span>
                                <span style="color: var(--text-dim);">➔</span>
                                <span class="seed-badge">+${seedMatch[4]} từ khóa mới</span>
                            </div>
                        `);
                        return;
                    }

                    // 5. Pre-filtering stats
                    if (trimmed.includes('Số từ khóa vượt qua vòng lọc') || trimmed.includes('Số từ khóa bị loại bỏ')) {
                        el.insertAdjacentHTML('beforeend', `
                            <div style="background: rgba(168, 85, 247, 0.08); padding: 5px 10px; border-radius: 6px; font-size: 11.5px; color: #d8b4fe;">
                                ${trimmed}
                            </div>
                        `);
                        return;
                    }

                    // 6. Generic system line
                    el.insertAdjacentHTML('beforeend', `
                        <div class="log-line">
                            <span class="log-time">${time}</span>
                            <span>${trimmed}</span>
                        </div>
                    `);
                });

                el.scrollTop = el.scrollHeight;
            } catch (err) {
                console.error('Error in appendLog:', err);
            }
        }

        function clearConsole() {
            document.getElementById('consoleBody').innerHTML = `
                <div class="log-phase-banner t3">
                    <span class="phase-tag">CLEARED</span>
                    <span class="phase-title">=== ĐÃ LÀM SẠCH NHẬT KÝ THỜI GIAN THỰC ===</span>
                </div>
            `;
        }

        function togglePassword(id) {
            const input = document.getElementById(id);
            input.type = input.type === 'password' ? 'text' : 'password';
        }

        async function refreshStats() {
            try {
                if (!isApiReady()) return;
                const res = await window.pywebview.api.get_stats(activeSessionId);
                if (res) {
                    document.getElementById('mRaw').innerText = (res.total_raw_keywords || 0).toLocaleString();
                    document.getElementById('mFiltered').innerText = ((res.total_raw_keywords || 0) - (res.filtered_out || 0)).toLocaleString();
                    document.getElementById('mAnalyzed').innerText = (res.analyzed_opportunities || 0).toLocaleString();
                    document.getElementById('mGems').innerText = (res.sweet_spot_gems || 0).toLocaleString();

                    const pendingBanner = document.getElementById('pendingQueueBanner');
                    const pendingCountEl = document.getElementById('pendingQueueCount');
                    const pendingCnt = res.pending_ai_count || 0;
                    if (pendingBanner && pendingCountEl) {
                        if (pendingCnt > 0) {
                            pendingCountEl.innerText = pendingCnt;
                            pendingBanner.style.display = 'flex';
                        } else {
                            pendingBanner.style.display = 'none';
                        }
                    }
                }
            } catch (e) {
                console.error('Error refreshStats:', e);
            }
        }

        async function loadSettings() {
            try {
                if (!isApiReady()) return;
                const cfg = await window.pywebview.api.get_settings();
                if (cfg) {
                    const serperEl = document.getElementById('inputSerperKey');
                    if (serperEl) serperEl.value = cfg.serper_key || '';
                    const aiModeEl = document.getElementById('selectAiMode');
                    if (aiModeEl) aiModeEl.value = (cfg.ai_mode === 'heuristic_auto') ? 'heuristic_auto' : 'antigravity_queue';
                    const dbHint = document.getElementById('dbPathHint');
                    if (dbHint) dbHint.innerText = 'Vị trí SQLite: ' + (cfg.db_path || 'product_opportunities.db');

                    const badge = document.getElementById('statusBadge');
                    const txt = document.getElementById('statusText');
                    const mode = cfg.ai_mode || 'antigravity_queue';
                    if (mode === 'heuristic_auto') {
                        badge.className = 'nav-status';
                        txt.innerText = 'Heuristic Tự Động (0đ Key)';
                    } else {
                        badge.className = 'nav-status';
                        txt.innerText = 'Antigravity IDE (0đ Key)';
                    }
                }
            } catch (e) {
                console.error('Error loadSettings:', e);
            }
        }

        async function waitForApi(maxMs = 5000) {
            if (isApiReady()) return true;
            const start = Date.now();
            while (Date.now() - start < maxMs) {
                if (isApiReady()) return true;
                await new Promise(r => setTimeout(r, 100));
            }
            return isApiReady();
        }

        async function saveSettings() {
            const btn = document.getElementById('btnSaveSettings');
            try {
                if (btn) btn.innerText = '⏳ Đang lưu...';
                const ready = await waitForApi(5000);
                if (!ready) {
                    alert('Hệ thống nền chưa kết nối xong với WebView2. Vui lòng bấm thử lại!');
                    return;
                }
                const serper = document.getElementById('inputSerperKey').value.trim();
                const aiMode = document.getElementById('selectAiMode') ? document.getElementById('selectAiMode').value : 'antigravity_queue';

                await window.pywebview.api.save_settings("", "antigravity", serper, aiMode);
                alert('✅ Đã lưu cấu hình vĩnh viễn vào User AppData thành công!');
                loadSettings();
            } catch (e) {
                alert('❌ Lỗi lưu cài đặt: ' + e);
            } finally {
                if (btn) btn.innerText = '💾 Lưu Cài Đặt (Vĩnh Viễn)';
            }
        }

        async function testSerperKey() {
            const btn = document.getElementById('btnTestSerper');
            const serper = document.getElementById('inputSerperKey').value.trim();

            if (!serper) {
                alert('Vui lòng nhập Serper.dev API Key trước khi kiểm tra!');
                document.getElementById('inputSerperKey').focus();
                return;
            }

            try {
                if (btn) {
                    btn.disabled = true;
                    btn.innerText = '⏳ Đang test...';
                }
                const ready = await waitForApi(5000);
                if (!ready) {
                    alert('Hệ thống nền chưa kết nối xong với WebView2. Vui lòng bấm thử lại!');
                    return;
                }

                const res = await window.pywebview.api.test_serper_connection(serper);
                if (res.success) {
                    alert('✅ ' + res.message);
                } else {
                    alert('❌ ' + res.message);
                }
            } catch (err) {
                alert('❌ Lỗi khi kiểm tra Serper: ' + err);
            } finally {
                if (btn) {
                    btn.disabled = false;
                    btn.innerText = '⚡ Test Serper';
                }
            }
        }

        async function testGeminiKey() {
            const btn = document.getElementById('btnTestKey');
            const key = document.getElementById('inputGeminiKey').value.trim();
            const model = document.getElementById('selectModel').value;

            if (!key) {
                alert('Vui lòng nhập Google Gemini API Key vào ô trước khi kiểm tra!');
                document.getElementById('inputGeminiKey').focus();
                return;
            }

            try {
                if (btn) {
                    btn.disabled = true;
                    btn.innerText = '⏳ Đang test...';
                }
                const ready = await waitForApi(5000);
                if (!ready) {
                    alert('Hệ thống nền chưa kết nối xong với WebView2. Vui lòng bấm thử lại!');
                    return;
                }

                const res = await window.pywebview.api.test_gemini_connection(key, model);
                if (res.success) {
                    alert('✅ ' + res.message);
                    const badge = document.getElementById('statusBadge');
                    const txt = document.getElementById('statusText');
                    if (badge) badge.className = 'nav-status';
                    if (txt) txt.innerText = `${model}: Sẵn Sàng`;
                } else {
                    alert('❌ ' + res.message);
                    const badge = document.getElementById('statusBadge');
                    const txt = document.getElementById('statusText');
                    if (badge) badge.className = 'nav-status dry';
                    if (txt) txt.innerText = 'Lỗi kết nối Gemini API';
                }
            } catch (err) {
                alert('❌ Lỗi khi kiểm tra: ' + err);
            } finally {
                if (btn) {
                    btn.disabled = false;
                    btn.innerText = '⚡ Test Gemini';
                }
            }
        }

        // LOAD TOPIC / SESSIONS VÀO DROPDOWN
        async function loadTopics() {
            try {
                if (!isApiReady()) return;
                const topics = await window.pywebview.api.get_topics();
                const dropdown = document.getElementById('selectTopicFilter');
                if (!dropdown) return;
                dropdown.innerHTML = '<option value="all">💎 Tất cả chủ đề (Toàn bộ kho dữ liệu)</option>';

                if (Array.isArray(topics)) {
                    topics.forEach((t, idx) => {
                        const opt = document.createElement('option');
                        opt.value = t.session_id;
                        const isNewest = idx === 0 ? ' [Mới nhất]' : '';
                        opt.innerText = `🎯${isNewest} ${t.topic_name} (${t.total_items} cơ hội)`;
                        dropdown.appendChild(opt);
                    });
                }

                if (activeSessionId && activeSessionId !== 'all') {
                    dropdown.value = activeSessionId;
                }
            } catch (e) {
                console.error('Error loadTopics:', e);
            }
        }

        async function loadOpportunities() {
            try {
                if (!isApiReady()) return;
                const minScore = parseFloat(document.getElementById('sliderScore').value);
                const query = document.getElementById('searchInput').value.trim();
                const selectVal = document.getElementById('selectTopicFilter').value;
                activeSessionId = selectVal;

                const intentEl = document.getElementById('selectIntentFilter');
                const intentVal = intentEl ? intentEl.value : 'all';

                const items = await window.pywebview.api.get_opportunities(minScore, query, selectVal, intentVal);
                currentOpportunitiesList = items || [];
                const container = document.getElementById('cardsList');
                if (!container) return;
                container.innerHTML = '';

                if (!items || items.length === 0) {
                    container.innerHTML = `
                        <div style="text-align: center; padding: 50px 20px; color: var(--text-muted); background: var(--bg-card); border-radius: 12px; border: 1px dashed var(--border);">
                            <div style="font-size: 28px; margin-bottom: 8px;">🔍</div>
                            <div style="font-size: 14px; font-weight: 600; color: var(--text-main);">Không tìm thấy cơ hội nào thuộc bộ lọc này</div>
                            <div style="font-size: 12px; margin-top: 4px;">Hãy thử giảm mức điểm tối thiểu, chọn "Tất cả chủ đề", hoặc sang Tab 1 chạy quét đợt mới.</div>
                        </div>
                    `;
                    return;
                }

                items.forEach((it, idx) => {
                    const score = parseFloat(it.opportunity_score) || 0;
                    let scoreClass = 'orange';
                    if (score >= 8.0) scoreClass = 'green';
                    else if (score < 6.0) scoreClass = 'red';

                    const card = document.createElement('div');
                    card.className = 'opp-card';

                    // Xử lý hiển thị số Vol chính xác của từ khóa cho tab Kho Vàng (không dùng >= chung chung)
                    let topicBadge = it.topic || '';
                    const volNum = parseInt(it.search_volume) || 0;
                    const volFormatted = volNum > 0 ? volNum.toLocaleString('vi-VN') : '';

                    if (volFormatted) {
                        if (topicBadge.includes('Vol >=')) {
                            // Thay thế "Vol >= 500" thành số Vol chính xác "Vol: 24.500"
                            topicBadge = topicBadge.replace(/Vol\s*>=\s*[\d,.]+/i, `Vol: ${volFormatted}`);
                        } else if (topicBadge && !topicBadge.includes('Vol:')) {
                            topicBadge = `${topicBadge} (Vol: ${volFormatted})`;
                        } else if (!topicBadge) {
                            topicBadge = `Vol: ${volFormatted}`;
                        }
                    }

                    card.innerHTML = `
                        <div class="opp-card-header">
                            <div class="opp-title-box">
                                <span class="badge-score ${scoreClass}">⭐ ${score.toFixed(1)}/10</span>
                                <span class="opp-entity-name">${it.entity_name || 'Chưa rõ tên'}</span>
                            </div>
                            <div class="opp-badges" style="display: flex; gap: 6px; align-items: center;">
                                ${topicBadge ? `<span class="badge-topic">🏷️ ${topicBadge}</span>` : ''}
                                <span class="badge-tag">${it.category}</span>
                                <span class="badge-tag" style="color: var(--accent-blue);">${it.search_intent}</span>
                                <button class="btn btn-secondary" style="padding: 3px 8px; font-size: 11px; margin-left: 6px;" title="Copy văn bản cơ hội này" onclick="copySingleCardText(${idx})">📋 Copy TXT</button>
                            </div>
                        </div>
                        <div class="opp-keyword">🔍 Từ khóa: "${it.keyword}"</div>
                        <div class="opp-summary">${it.ai_summary}</div>
                    `;
                    container.appendChild(card);
                });
            } catch (e) {
                console.error('Error loadOpportunities:', e);
            }
        }

        async function deleteCurrentTopic() {
            try {
                const dropdown = document.getElementById('selectTopicFilter');
                const sessId = dropdown.value;
                if (sessId === 'all') {
                    alert('Vui lòng chọn một chủ đề cụ thể trong dropdown để xóa!');
                    return;
                }

                const topicName = dropdown.options[dropdown.selectedIndex].text;
                if (confirm(`Bạn có chắc chắn muốn xóa toàn bộ từ khóa và sản phẩm thuộc đợt:\n"${topicName}"?`)) {
                    await window.pywebview.api.delete_topic(sessId);
                    activeSessionId = 'all';
                    await loadTopics();
                    await loadOpportunities();
                    refreshStats();
                    alert('Đã xóa thành công đợt quét!');
                }
            } catch (e) {
                alert('Lỗi xóa: ' + e);
            }
        }

        async function renameCurrentTopic() {
            try {
                if (!isApiReady()) return;
                const dropdown = document.getElementById('selectTopicFilter');
                const sessId = dropdown.value;
                if (!sessId || sessId === 'all') {
                    alert('Vui lòng chọn một chủ đề cụ thể trong dropdown để đổi tên!');
                    return;
                }

                const currentText = dropdown.options[dropdown.selectedIndex].text;
                // Loại bỏ icon và số cơ hội ở đuôi
                const currentName = currentText.replace(/^🎯\s*(\[Mới nhất\]\s*)?/, '').replace(/\s*\(\d+.*?\)$/, '').trim();
                const newName = prompt('Nhập tên mới cho chủ đề này:', currentName);
                if (!newName || !newName.trim() || newName.trim() === currentName) {
                    return;
                }

                const ok = await window.pywebview.api.rename_topic(sessId, newName.trim());
                if (ok) {
                    activeSessionId = sessId;
                    await loadTopics();
                    dropdown.value = sessId;
                    await loadOpportunities();
                    refreshStats();
                } else {
                    alert('Đổi tên chủ đề thất bại!');
                }
            } catch (err) {
                alert('Lỗi khi đổi tên: ' + err);
            }
        }

        async function startFullPipeline() {
            if (isRunning) return;
            isRunning = true;
            document.getElementById('runSpinner').style.display = 'inline-block';
            document.getElementById('runText').innerText = 'ĐANG CÀO TRENDS & XỬ LÝ...';
            document.getElementById('btnRunAll').disabled = true;

            const pCont = document.getElementById('trendProgressContainer');
            if (pCont) pCont.style.display = 'block';
            document.getElementById('trendProgressBar').style.width = '0%';
            document.getElementById('trendProgressPercent').innerText = '0%';
            document.getElementById('trendProgressText').innerText = 'Đang khởi động cào Google Trends...';

            const minVolume = parseInt(document.getElementById('selectMinVolume').value) || 0;
            const trendHours = parseInt(document.getElementById('selectTrendHours').value) || 168;
            const aiLimit = parseInt(document.getElementById('sliderAi').value) || 15;
            const topicMode = document.getElementById('selectTopicMode') ? document.getElementById('selectTopicMode').value : 'topic_1';

            await window.pywebview.api.start_pipeline(minVolume, trendHours, aiLimit, topicMode);

            // BẮT ĐẦU POLLING LOG TỰ ĐỘNG - 100% KHÔNG BAO GIỜ DEADLOCK
            if (logPollTimer) clearInterval(logPollTimer);
            logPollTimer = setInterval(async () => {
                try {
                    if (!window.pywebview || !window.pywebview.api) return;
                    const logs = await window.pywebview.api.pop_logs();
                    if (logs && logs.length > 0) {
                        logs.forEach(msg => appendLog(msg));
                    }
                    const status = await window.pywebview.api.check_pipeline_status();
                    if (status && !status.is_running && status.finished_info) {
                        clearInterval(logPollTimer);
                        onPipelineFinished(status.finished_info.session_id, status.finished_info.topic);
                    }
                } catch (err) {
                    console.error('Poll error:', err);
                }
            }, 200);
        }

        function openAntigravityQueueModal(count) {
            const countEl = document.getElementById('modalPendingCount');
            if (countEl) countEl.innerText = count || 0;
            const modal = document.getElementById('antigravityQueueModal');
            if (modal) modal.classList.add('show');
        }

        function closeAntigravityQueueModal() {
            const modal = document.getElementById('antigravityQueueModal');
            if (modal) modal.classList.remove('show');
        }

        function copyAntigravityCommand(fromModal = false) {
            const cmd = 'phân tích từ khóa mới';
            copyToClipboard(cmd, '✅ Đã copy lệnh "phân tích từ khóa mới"! Hãy dán vào khung chat Antigravity IDE.');
            if (fromModal) {
                const btn = document.getElementById('btnCopyModalCmd');
                if (btn) {
                    const old = btn.innerText;
                    btn.innerText = '✅ Đã Copy!';
                    setTimeout(() => { btn.innerText = old; }, 1800);
                }
            }
        }

        async function checkAndShowQueuePopup(sessionId) {
            try {
                if (!isApiReady()) return;
                const st = await window.pywebview.api.get_stats(sessionId || 'all');
                if (st && st.pending_ai_count > 0) {
                    openAntigravityQueueModal(st.pending_ai_count);
                }
            } catch (e) {
                console.error('Queue popup check error:', e);
            }
        }

        function onPipelineFinished(newSessionId, newTopic) {
            isRunning = false;
            document.getElementById('runSpinner').style.display = 'none';
            document.getElementById('runText').innerText = '▶ CHẠY TOÀN BỘ 4 TẦNG';
            document.getElementById('btnRunAll').disabled = false;
            activeSessionId = newSessionId;
            refreshStats();
            checkAndShowQueuePopup(newSessionId);

            const el = document.getElementById('consoleBody');
            if (el) {
                el.insertAdjacentHTML('beforeend', `
                    <div class="log-switch-card">
                        <div>
                            <div style="font-weight: 700; color: var(--primary);">🎯 Đã xử lý xong chủ đề: "${newTopic}"</div>
                            <div style="font-size: 11.5px; color: var(--text-muted); margin-top: 2px;">Nếu dùng Antigravity Queue, hãy copy lệnh "phân tích từ khóa mới" dán vào khung chat IDE.</div>
                        </div>
                        <button class="btn btn-primary" onclick="openAndSelectTopic('${newSessionId}')">👉 Mở Kho Cơ Hội Xem Ngay</button>
                    </div>
                `);
                el.scrollTop = el.scrollHeight;
            }
        }

        // DEEP KEYWORD SEARCH PIPELINE HANDLERS
        function setDeepSeed(term) {
            const input = document.getElementById('inputDeepKeyword');
            if (input) {
                input.value = term;
                input.focus();
            }
        }

        function clearDeepConsole() {
            const el = document.getElementById('deepConsoleBody');
            if (el) {
                el.innerHTML = `
                    <div class="log-phase-banner t1">
                        <span class="phase-tag">CLEARED</span>
                        <span class="phase-title">=== ĐÃ LÀM SẠCH NHẬT KÝ NGHIÊN CỨU TỪ KHÓA SÂU ===</span>
                    </div>
                `;
            }
        }

        async function startDeepSearchPipeline() {
            if (isRunning) return;
            const input = document.getElementById('inputDeepKeyword');
            const seed = input ? input.value.trim() : '';
            if (!seed) {
                alert('Vui lòng nhập từ khóa hạt giống cần nghiên cứu (ví dụ: "peel da" hoặc "meso mụn phan thiết")!');
                if (input) input.focus();
                return;
            }

            isRunning = true;
            document.getElementById('deepRunSpinner').style.display = 'inline-block';
            document.getElementById('deepRunText').innerText = 'ĐANG ĐÀO SÂU TỪ KHÓA...';
            document.getElementById('btnRunDeep').disabled = true;

            const location = document.getElementById('selectDeepLocation').value;
            const timeRange = document.getElementById('selectDeepTimeRange').value;
            const targetCount = parseInt(document.getElementById('selectDeepLimit').value) || 100;
            const aiLimit = parseInt(document.getElementById('sliderDeepAi').value) || 25;

            clearDeepConsole();
            const pCont = document.getElementById('deepProgressContainer');
            if (pCont) pCont.style.display = 'block';
            document.getElementById('deepProgressBar').style.width = '0%';
            document.getElementById('deepProgressPercent').innerText = '0%';
            document.getElementById('deepProgressText').innerText = 'Đang cào dữ liệu Google & Serper.dev...';

            appendDeepLog(`>>> BẮT ĐẦU PIPELINE NGHIÊN CỨU TỪ KHÓA SÂU (SERPER.DEV & AI) <<<`);
            appendDeepLog(`[TẦNG 1 - DATA MINING]: Đang cào dữ liệu Google SERP, Suggestions và Autocomplete cho "${seed}" (${location})...`);

            try {
                await window.pywebview.api.start_deep_pipeline(seed, location, timeRange, targetCount, aiLimit, "all");
            } catch (err) {
                alert('Lỗi khởi động Deep Search Pipeline: ' + err);
                isRunning = false;
                document.getElementById('deepRunSpinner').style.display = 'none';
                document.getElementById('deepRunText').innerText = '🚀 ĐÀO ~100 TỪ KHÓA & PHÂN TÍCH';
                document.getElementById('btnRunDeep').disabled = false;
                return;
            }

            if (logPollTimer) clearInterval(logPollTimer);
            logPollTimer = setInterval(async () => {
                try {
                    if (!window.pywebview || !window.pywebview.api) return;
                    const logs = await window.pywebview.api.pop_logs();
                    if (logs && logs.length > 0) {
                        logs.forEach(msg => {
                            appendLog(msg);
                            appendDeepLog(msg);
                        });
                    }
                    const status = await window.pywebview.api.check_pipeline_status();
                    if (status && !status.is_running && status.finished_info) {
                        clearInterval(logPollTimer);
                        onDeepPipelineFinished(status.finished_info.session_id, status.finished_info.topic);
                    }
                } catch (err) {
                    console.error('Deep Poll error:', err);
                }
            }, 200);
        }

        function appendDeepLog(rawText) {
            try {
                if (!rawText || typeof rawText !== 'string' || !rawText.trim()) return;
                const el = document.getElementById('deepConsoleBody');
                if (!el) return;
                const lines = rawText.split('\n');

                lines.forEach(line => {
                    const trimmed = line.trim();
                    if (!trimmed) return;

                    if (trimmed.includes('>>> BẮT ĐẦU PIPELINE NGHIÊN CỨU')) {
                        el.insertAdjacentHTML('beforeend', `
                            <div class="log-phase-banner t1">
                                <span class="phase-tag">KHỞI ĐỘNG</span>
                                <span class="phase-title">🚀 NGHIÊN CỨU TỪ KHÓA SÂU: GOOGLE SERP & REALTIME SUGGESTIONS</span>
                            </div>
                        `);
                        return;
                    }
                    if (trimmed.includes('[TẦNG 1 - DATA MINING]')) {
                        el.insertAdjacentHTML('beforeend', `
                            <div class="log-phase-banner t1">
                                <span class="phase-tag">TẦNG 1</span>
                                <span class="phase-title">🔎 DATA MINING: THU THẬP TỪ KHÓA THẬT QUA SERPER.DEV & GOOGLE AUTOCOMPLETE</span>
                            </div>
                        `);
                        return;
                    }
                    if (trimmed.includes('[TẦNG 2 & 3 - AI INTELLIGENCE]')) {
                        el.insertAdjacentHTML('beforeend', `
                            <div class="log-phase-banner t3">
                                <span class="phase-tag">TẦNG 2 & 3</span>
                                <span class="phase-title">🤖 AI INTELLIGENCE: SERPER AUDIT ĐỐI THỦ & PHÂN TÍCH CƠ HỘI</span>
                            </div>
                        `);
                        return;
                    }
                    if (trimmed.includes('HOÀN TẤT TOÀN BỘ PIPELINE NGHIÊN CỨU TỪ KHÓA')) {
                        const pBar = document.getElementById('deepProgressBar');
                        const pText = document.getElementById('deepProgressText');
                        const pPct = document.getElementById('deepProgressPercent');
                        if (pBar) pBar.style.width = '100%';
                        if (pPct) pPct.innerText = '100%';
                        if (pText) pText.innerText = '🎉 Hoàn tất 100% nghiên cứu sâu! Dữ liệu đã cất vào Kho Cơ Hội Vàng.';
                        el.insertAdjacentHTML('beforeend', `
                            <div class="log-phase-banner done">
                                <span class="phase-tag">HOÀN TẤT</span>
                                <span class="phase-title">🎉 HOÀN THÀNH NGHIÊN CỨU SÂU! ĐÃ CẤT TẤT CẢ CƠ HỘI VÀO SQLITE & BÁO CÁO CSV</span>
                            </div>
                        `);
                        return;
                    }

                    if (trimmed.startsWith('[#') && trimmed.includes('->')) {
                        const deepMatch = trimmed.match(/\[#(\d+\/\d+)\]\s*'([^']+)'\s*->\s*⭐?\s*([\d\.]+)\/10\s*\|\s*(.*?)\|\s*(.*)/);
                        if (deepMatch) {
                            const idx = deepMatch[1];
                            const kw = deepMatch[2];
                            const score = parseFloat(deepMatch[3]) || 0;
                            const sellText = deepMatch[4].trim();
                            const entity = deepMatch[5].trim();
                            const isSell = sellText.includes('THƯƠNG MẠI') || sellText.includes('BÁN ĐƯỢC');

                            const [cIdx, cTot] = idx.split('/').map(Number);
                            if (cTot > 0) {
                                const pct = Math.min(100, Math.round((cIdx / cTot) * 100));
                                const pBar = document.getElementById('deepProgressBar');
                                const pText = document.getElementById('deepProgressText');
                                const pPct = document.getElementById('deepProgressPercent');
                                if (pBar) pBar.style.width = pct + '%';
                                if (pPct) pPct.innerText = pct + '%';
                                if (pText) pText.innerText = `Gemini AI đang bóc tách cơ hội: ${cIdx} / ${cTot} từ khóa (${pct}%)`;
                            }

                            let scoreClass = 'orange';
                            if (score >= 8.0) scoreClass = 'green';
                            else if (score < 6.0) scoreClass = 'red';

                            el.insertAdjacentHTML('beforeend', `
                                <div class="log-opp-row">
                                    <span class="log-idx">[#${idx}]</span>
                                    <span class="log-kw">"${kw}"</span>
                                    <span style="color: var(--text-dim);">➔</span>
                                    <span class="log-score ${scoreClass}">⭐ ${score.toFixed(1)}/10</span>
                                    <span class="log-sell-tag ${isSell ? 'sell-yes' : 'sell-no'}">${sellText}</span>
                                    <span class="log-entity" title="${entity}">${entity}</span>
                                </div>
                            `);
                            return;
                        } else {
                            const scoreMatch = trimmed.match(/⭐\s*([\d.]+)\/10/);
                            const score = scoreMatch ? parseFloat(scoreMatch[1]) : 7.0;
                            let scoreClass = 'orange';
                            if (score >= 8.0) scoreClass = 'green';
                            else if (score < 6.0) scoreClass = 'red';

                            el.insertAdjacentHTML('beforeend', `
                                <div class="log-opp-row">
                                    <span class="log-kw">${trimmed}</span>
                                    <span class="log-score ${scoreClass}" style="margin-left: auto;">⭐ ${score.toFixed(1)}/10</span>
                                </div>
                            `);
                            return;
                        }
                    }

                    el.insertAdjacentHTML('beforeend', `
                        <div class="log-line">
                            <span class="log-time">${getTimeStr()}</span>
                            <span>${trimmed}</span>
                        </div>
                    `);
                });

                el.scrollTop = el.scrollHeight;
            } catch (err) {
                console.error('appendDeepLog error:', err);
            }
        }

        function onDeepPipelineFinished(newSessionId, newTopic) {
            isRunning = false;
            document.getElementById('deepRunSpinner').style.display = 'none';
            document.getElementById('deepRunText').innerText = '🚀 ĐÀO ~100 TỪ KHÓA & PHÂN TÍCH';
            document.getElementById('btnRunDeep').disabled = false;
            activeSessionId = newSessionId;
            refreshStats();
            checkAndShowQueuePopup(newSessionId);

            const el = document.getElementById('deepConsoleBody');
            if (el) {
                el.insertAdjacentHTML('beforeend', `
                    <div class="log-switch-card">
                        <div>
                            <div style="font-weight: 800; color: var(--primary); font-size: 13.5px;">✅ Đã hoàn tất nghiên cứu: "${newTopic}"</div>
                            <div style="font-size: 11.5px; color: var(--text-muted); margin-top: 2px;">Dữ liệu ~100 từ khóa thật đã được phân tích và lưu riêng vào Kho Cơ Hội Vàng.</div>
                        </div>
                        <button class="btn btn-primary" onclick="openAndSelectTopic('${newSessionId}')">💎 Mở Kho Cơ Hội Xem Ngay</button>
                    </div>
                `);
                el.scrollTop = el.scrollHeight;
            }
        }

        async function openAndSelectTopic(sessionId) {
            switchTab('database');
            await loadTopics();
            const dropdown = document.getElementById('selectTopicFilter');
            if (dropdown && sessionId) {
                dropdown.value = sessionId;
            }
            await loadOpportunities();
        }

        // XUẤT CSV VÀ HIỂN THỊ MODAL ĐƯỜNG DẪN RÕ RÀNG
        async function exportCsv() {
            try {
                const dropdown = document.getElementById('selectTopicFilter');
                const sessId = dropdown ? dropdown.value : activeSessionId;
                let topicName = '';
                if (dropdown && dropdown.selectedIndex >= 0 && sessId !== 'all') {
                    topicName = dropdown.options[dropdown.selectedIndex].text.replace(/^[🎯💎\s]+/, '').split('(')[0].trim();
                }

                const res = await window.pywebview.api.export_csv(sessId, topicName);
                latestExportedPath = res.filepath;
                latestExportedFolder = res.folder;

                document.getElementById('exportFolderText').innerText = res.folder;
                document.getElementById('exportFileText').innerText = `${res.filename} (${res.count} cơ hội sản phẩm)`;
                document.getElementById('exportModal').classList.add('show');
            } catch (e) {
                alert('Lỗi xuất file: ' + e);
            }
        }

        function closeExportModal() {
            document.getElementById('exportModal').classList.remove('show');
        }

        async function openExportFolder() {
            if (latestExportedFolder) {
                await window.pywebview.api.open_folder(latestExportedFolder);
            }
        }

        async function openExportedFile() {
            if (latestExportedPath) {
                await window.pywebview.api.open_file(latestExportedPath);
            }
        }

        async function openDatabaseFolder() {
            await window.pywebview.api.open_folder();
        }

        async function resetDatabase() {
            if (confirm('Bạn có chắc chắn muốn xóa toàn bộ từ khóa và sản phẩm trong SQLite?')) {
                await window.pywebview.api.reset_db();
                activeSessionId = 'all';
                await loadTopics();
                refreshStats();
                loadOpportunities();
                alert('Đã làm sạch database!');
            }
        }

        let isAppInitialized = false;

        
        // ============================================================
        // QUẢN LÝ CHỦ ĐỀ NGHIÊN CỨU DYNAMIC (ADMIN TỰ THÊM/SỬA/XÓA)
        // ============================================================
        let currentResearchTopics = [];

        let lastTopicsSignature = '';
        let knownTopicIds = new Set();

        async function loadResearchTopics(forceSync = false) {
            try {
                if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.get_research_topics) {
                    return;
                }
                const topics = await window.pywebview.api.get_research_topics();
                if (Array.isArray(topics) && topics.length > 0) {
                    const sig = topics.map(t => `${t.id}|${t.name}|${t.description || ''}`).join(';;');
                    // Phát hiện chủ đề hoàn toàn mới vừa được IDE/MCP tạo từ xa
                    const newlyAdded = (knownTopicIds.size > 0)
                        ? topics.find(t => !knownTopicIds.has(t.id))
                        : null;

                    if (forceSync || sig !== lastTopicsSignature) {
                        lastTopicsSignature = sig;
                        currentResearchTopics = topics;
                        knownTopicIds = new Set(topics.map(t => t.id));
                        renderTopicDropdown(newlyAdded ? newlyAdded.id : null);
                        renderTopicManagerList();
                    }
                }
            } catch (err) {
                console.error("Lỗi khi tải danh sách chủ đề nghiên cứu:", err);
            }
        }

        function renderTopicDropdown(preferredId = null) {
            const selectEl = document.getElementById('selectTopicMode');
            if (!selectEl) return;
            const currentVal = preferredId || selectEl.value;

            selectEl.innerHTML = '';
            currentResearchTopics.forEach(t => {
                const opt = document.createElement('option');
                opt.value = t.id;
                const icon = t.is_default ? (t.id === 'topic_2' ? '⚡' : '🌿') : '🏷️';
                opt.textContent = `${icon} ${t.name}`;
                selectEl.appendChild(opt);
            });

            if (currentResearchTopics.some(t => t.id === currentVal)) {
                selectEl.value = currentVal;
            } else if (currentResearchTopics.length > 0) {
                selectEl.value = currentResearchTopics[0].id;
            }
            onTopicModeChanged();
        }

        function onTopicModeChanged() {
            const selectEl = document.getElementById('selectTopicMode');
            const descEl = document.getElementById('topicDescText');
            if (!selectEl || !descEl) return;
            const curTopic = currentResearchTopics.find(t => t.id === selectEl.value);
            if (curTopic && curTopic.description) {
                descEl.textContent = `Ngành hàng: ${curTopic.name} — ${curTopic.description}. Tầng 2 (Serper.dev) sẽ lọc chuẩn xác theo ngành hàng này.`;
            } else {
                descEl.textContent = 'Tầng 1 cào xu hướng Google Trends theo Khối lượng tìm kiếm bạn chọn. Tầng 2 (Serper.dev) sẽ lọc chuẩn xác theo ngành hàng đã chọn.';
            }
        }

        async function openTopicManagerModal() {
            const modal = document.getElementById('modalTopicManager');
            if (modal) {
                modal.classList.add('show');
                hideTopicForm();
                await loadResearchTopics(true);
            }
        }

        // Tự động đồng bộ chủ đề mới tạo từ Antigravity IDE / MCP mỗi 5 giây và khi quay lại tab
        setInterval(() => {
            if (!document.hidden) {
                loadResearchTopics(false);
            }
        }, 5000);
        window.addEventListener('focus', () => loadResearchTopics(false));

        function closeTopicManagerModal() {
            const modal = document.getElementById('modalTopicManager');
            if (modal) {
                modal.classList.remove('show');
            }
        }

        function renderTopicManagerList() {
            const listEl = document.getElementById('topicListContainer');
            if (!listEl) return;
            listEl.innerHTML = '';

            if (currentResearchTopics.length === 0) {
                listEl.innerHTML = '<div style="font-size: 12px; color: var(--text-muted); text-align: center; padding: 12px;">Đang tải danh sách chủ đề...</div>';
                return;
            }

            currentResearchTopics.forEach(t => {
                const item = document.createElement('div');
                item.style.cssText = 'background: var(--bg-card); border: 1px solid var(--border); border-radius: 10px; padding: 10px 14px; display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap;';

                const left = document.createElement('div');
                left.style.cssText = 'display: flex; flex-direction: column; gap: 3px; flex: 1; min-width: 200px;';

                const titleRow = document.createElement('div');
                titleRow.style.cssText = 'display: flex; align-items: center; gap: 8px; flex-wrap: wrap;';

                const nameSpan = document.createElement('span');
                nameSpan.style.cssText = 'font-weight: 800; font-size: 13px; color: var(--text-main);';
                nameSpan.textContent = (t.is_default ? (t.id === 'topic_2' ? '⚡ ' : '🌿 ') : '🏷️ ') + t.name;
                titleRow.appendChild(nameSpan);

                const badge = document.createElement('span');
                if (t.is_default) {
                    badge.style.cssText = 'font-size: 10px; font-weight: 700; padding: 2px 7px; border-radius: 12px; background: rgba(59, 130, 246, 0.15); color: #3b82f6; border: 1px solid rgba(59, 130, 246, 0.3);';
                    badge.textContent = '🔒 Khóa Cứng (Mặc Định)';
                } else {
                    badge.style.cssText = 'font-size: 10px; font-weight: 700; padding: 2px 7px; border-radius: 12px; background: rgba(16, 185, 129, 0.15); color: #10b981; border: 1px solid rgba(16, 185, 129, 0.3);';
                    badge.textContent = '✨ Admin Tạo';
                }
                titleRow.appendChild(badge);
                left.appendChild(titleRow);

                if (t.description) {
                    const descSpan = document.createElement('span');
                    descSpan.style.cssText = 'font-size: 11.5px; color: var(--text-muted);';
                    descSpan.textContent = t.description;
                    left.appendChild(descSpan);
                }

                const seedCount = (t.seed_keywords || '').split(',').filter(s => s.trim().length > 0).length;
                const seedInfo = document.createElement('span');
                seedInfo.style.cssText = 'font-size: 11px; color: var(--primary);';
                seedInfo.textContent = `🌱 ${seedCount} từ khóa hạt giống (Seeds)`;
                left.appendChild(seedInfo);

                item.appendChild(left);

                const right = document.createElement('div');
                right.style.cssText = 'display: flex; gap: 6px; align-items: center;';

                if (t.is_default) {
                    const lockLabel = document.createElement('span');
                    lockLabel.style.cssText = 'font-size: 11px; color: var(--text-dim); font-weight: 600;';
                    lockLabel.textContent = 'Mặc định';
                    right.appendChild(lockLabel);
                } else {
                    const btnEdit = document.createElement('button');
                    btnEdit.className = 'btn btn-secondary';
                    btnEdit.style.cssText = 'font-size: 11.5px; padding: 4px 10px; min-height: 28px; width: auto;';
                    btnEdit.textContent = '✏️ Sửa';
                    btnEdit.onclick = () => editTopic(t.id);
                    right.appendChild(btnEdit);

                    const btnDelete = document.createElement('button');
                    btnDelete.className = 'btn btn-secondary';
                    btnDelete.style.cssText = 'font-size: 11.5px; padding: 4px 10px; min-height: 28px; width: auto; color: var(--danger); border-color: rgba(239, 68, 68, 0.3);';
                    btnDelete.textContent = '🗑️ Xóa';
                    btnDelete.onclick = () => deleteTopic(t.id, t.name);
                    right.appendChild(btnDelete);
                }

                item.appendChild(right);
                listEl.appendChild(item);
            });
        }

        function showNewTopicForm() {
            document.getElementById('editTopicId').value = '';
            document.getElementById('inputTopicName').value = '';
            document.getElementById('inputTopicDesc').value = '';
            document.getElementById('inputTopicSeeds').value = '';
            document.getElementById('inputTopicFilterKw').value = '';
            document.getElementById('topicFormTitle').textContent = '➕ Thêm Chủ Đề Nghiên Cứu Mới';
            document.getElementById('btnSaveTopic').textContent = '💾 Lưu Chủ Đề';
            document.getElementById('topicFormCard').style.display = 'block';
            document.getElementById('inputTopicName').focus();
        }

        function hideTopicForm() {
            document.getElementById('topicFormCard').style.display = 'none';
        }

        function editTopic(topicId) {
            const topic = currentResearchTopics.find(t => t.id === topicId);
            if (!topic) return;

            document.getElementById('editTopicId').value = topic.id;
            document.getElementById('inputTopicName').value = topic.name;
            document.getElementById('inputTopicDesc').value = topic.description || '';
            document.getElementById('inputTopicSeeds').value = topic.seed_keywords || '';
            document.getElementById('inputTopicFilterKw').value = topic.filter_keywords || '';
            document.getElementById('topicFormTitle').textContent = `✏️ Chỉnh Sửa Chủ Đề: ${topic.name}`;
            document.getElementById('btnSaveTopic').textContent = '💾 Cập Nhật';
            document.getElementById('topicFormCard').style.display = 'block';
            document.getElementById('inputTopicName').focus();
        }

        async function submitTopicForm() {
            const editId = document.getElementById('editTopicId').value.trim();
            const name = document.getElementById('inputTopicName').value.trim();
            const desc = document.getElementById('inputTopicDesc').value.trim();
            const seeds = document.getElementById('inputTopicSeeds').value.trim();
            const filterKw = document.getElementById('inputTopicFilterKw').value.trim();

            if (!name) {
                alert('Vui lòng nhập tên ngành hàng / chủ đề!');
                return;
            }

            try {
                if (editId) {
                    const res = await window.pywebview.api.update_research_topic(editId, name, desc, seeds, filterKw, '');
                    if (res && res.success) {
                        hideTopicForm();
                        await loadResearchTopics();
                        alert(`Đã cập nhật chủ đề "${name}" thành công!`);
                    } else {
                        alert('Lỗi cập nhật: ' + (res ? res.error : 'Không rõ nguyên nhân'));
                    }
                } else {
                    const res = await window.pywebview.api.add_research_topic(name, desc, seeds, filterKw, '');
                    if (res && res.success) {
                        hideTopicForm();
                        await loadResearchTopics();
                        if (res.topic && res.topic.id) {
                            const sel = document.getElementById('selectTopicMode');
                            if (sel) sel.value = res.topic.id;
                            onTopicModeChanged();
                        }
                        alert(`Đã thêm thành công chủ đề "${name}"!`);
                    } else {
                        alert('Lỗi thêm chủ đề: ' + (res ? res.error : 'Không rõ nguyên nhân'));
                    }
                }
            } catch (err) {
                console.error('Lỗi khi gửi form chủ đề:', err);
                alert('Lỗi kết nối API: ' + err);
            }
        }

        async function deleteTopic(topicId, topicName) {
            if (!confirm(`Bạn có chắc chắn muốn xóa chủ đề "${topicName}" không?\n(Lưu ý: Không thể hoàn tác)`)) {
                return;
            }
            try {
                const res = await window.pywebview.api.delete_research_topic(topicId);
                if (res && res.success) {
                    await loadResearchTopics();
                    alert(res.message || `Đã xóa thành công chủ đề "${topicName}"!`);
                } else {
                    alert(res.message || 'Không thể xóa chủ đề này.');
                }
            } catch (err) {
                console.error('Lỗi khi xóa chủ đề:', err);
                alert('Lỗi kết nối API: ' + err);
            }
        }

        async function initApp() {
            if (isAppInitialized || !isApiReady()) return;
            isAppInitialized = true;
            try {
                await loadSettings();
                await refreshStats();
                await loadResearchTopics();
            } catch (e) {
                console.error('Lỗi khi nạp dữ liệu ban đầu:', e);
            }
        }

        function startApp() {
            if (isApiReady()) {
                initApp();
            } else {
                window.addEventListener('pywebviewready', () => {
                    initApp();
                });
                let count = 0;
                const poll = setInterval(() => {
                    count++;
                    if (isApiReady()) {
                        clearInterval(poll);
                        initApp();
                    } else if (count > 50) {
                        clearInterval(poll);
                    }
                }, 80);
            }
        }

        let cachedMcpInfo = null;
        async function loadMcpEndpointInfo() {
            try {
                const res = await fetch('/api/mcp-info');
                if (res.ok) {
                    cachedMcpInfo = await res.json();
                    const el = document.getElementById('mcpEndpointUrl');
                    if (el && cachedMcpInfo.mcp_url) {
                        el.textContent = cachedMcpInfo.mcp_url;
                    }
                }
            } catch (e) {}
        }

        async function copyMcpConfigJson() {
            if (!cachedMcpInfo) await loadMcpEndpointInfo();
            const url = (cachedMcpInfo && cachedMcpInfo.mcp_url) || (window.location.origin + '/mcp');
            const snippet = JSON.stringify({
                mcpServers: {
                    "keyword-hunter": { url: url }
                }
            }, null, 2);
            try {
                await navigator.clipboard.writeText(snippet);
                alert('✅ Đã copy JSON cấu hình MCP!\n\nEndpoint: ' + url);
            } catch (e) {
                prompt('Copy đoạn JSON cấu hình MCP bên dưới:', snippet);
            }
        }

        function copyTextSafe(text, btnEl) {
            const done = () => {
                if (btnEl) {
                    const old = btnEl.textContent;
                    btnEl.textContent = '✅ Đã Copy!';
                    setTimeout(() => { btnEl.textContent = old; }, 1800);
                }
            };
            if (navigator.clipboard && window.isSecureContext) {
                navigator.clipboard.writeText(text).then(done).catch(() => fallbackCopy(text, done));
            } else {
                fallbackCopy(text, done);
            }
        }

        function fallbackCopy(text, onDone) {
            const ta = document.createElement('textarea');
            ta.value = text;
            ta.style.position = 'fixed';
            ta.style.left = '-9999px';
            ta.style.top = '0';
            document.body.appendChild(ta);
            ta.focus();
            ta.select();
            try {
                document.execCommand('copy');
                if (onDone) onDone();
            } catch (e) {
                prompt('Copy lệnh bên dưới:', text);
            }
            document.body.removeChild(ta);
        }

        function copyReviewStrategyCmd(productName, btnEl) {
            const pName = productName || 'sản phẩm vừa soi';
            const cmd = `Dùng MCP keyword-hunter gọi hunter_query_review_audits để đọc bản Soi Review mới nhất của sản phẩm "${pName}". Dựa trực tiếp vào tên sản phẩm và toàn bộ bình luận khen thật (4-5★) vs chê thật (1-3★), hãy xuất cho tôi bộ INSIGHT LÀM SẢN PHẨM REUP / CẢI TIẾN gồm: (1) Điểm mạnh cốt lõi phải giữ nguyên từ review khen thật; (2) Lỗi/nỗi đau đối thủ cần khắc phục triệt để từ review chê thật; (3) Đề xuất định vị sản phẩm Reup theo đúng tên "${pName}" (công thức/bao bì/tem mác/combo/giá bán) + 3 góc Hook content TikTok/Shopee đánh thẳng nỗi đau đối thủ; (4) Chốt NÊN LÀM / CÂN NHẮC / KHÔNG NÊN LÀM (chấm 1-10) rồi gọi hunter_submit_review_strategy lưu toàn bộ kết quả về Web.`;
            copyTextSafe(cmd, btnEl);
        }

        function escapeHtml(str) {
            return String(str == null ? '' : str)
                .replace(/&/g, '&amp;')
                .replace(/</g, '&lt;')
                .replace(/>/g, '&gt;')
                .replace(/"/g, '&quot;')
                .replace(/'/g, '&#39;');
        }

        async function loadSampleReviews() {
            try {
                const sample = await window.pywebview.api.get_sample_reviews();
                document.getElementById('inputReviewProduct').value = 'Tai nghe không dây chống ồn (Mẫu đối thủ)';
                document.getElementById('inputReviewUrl').value = 'https://shopee.vn/tai-nghe-khong-day-chong-on-sample';
                document.getElementById('inputShopAge').value = '';
                document.getElementById('chkShopMall').checked = false;
                document.getElementById('inputReviewRaw').value = sample || '';
                const adv = document.getElementById('reviewAdvancedBox');
                if (adv) adv.open = true;
            } catch (err) {
                alert('Không nạp được dữ liệu mẫu: ' + err);
            }
        }

        async function runReviewAudit() {
            const product = (document.getElementById('inputReviewProduct').value || '').trim();
            const url = (document.getElementById('inputReviewUrl').value || '').trim();
            const raw = (document.getElementById('inputReviewRaw').value || '').trim();
            const isMall = document.getElementById('chkShopMall').checked;
            const ageStr = (document.getElementById('inputShopAge').value || '').trim();
            const shopAge = ageStr === '' ? null : parseInt(ageStr, 10);

            if (!url && !raw && !product) {
                alert('Vui lòng dán Link Shopee / TikTok Shop (hoặc bấm "Nạp Dữ Liệu Mẫu Thử Ngay").');
                return;
            }
            const btn = document.getElementById('btnRunReviewAudit');
            btn.disabled = true;
            btn.textContent = '⏳ Đang soi & chấm điểm...';
            try {
                const res = await window.pywebview.api.audit_product_reviews(product, raw, url, isMall, shopAge);
                if (!res || !res.success) {
                    alert((res && res.error) || 'Lỗi khi chấm điểm review.');
                    return;
                }
                renderReviewAuditResult(res);
                await loadReviewHistory();
            } catch (err) {
                alert('Lỗi gọi API Soi Review: ' + err);
            } finally {
                btn.disabled = false;
                btn.textContent = '🛡️ SOI REVIEW & CHẤM ĐIỂM NGAY';
            }
        }

        async function copyChromeBookmarklet() {
            const apiBase = window.location.origin;
            const script = `(async()=>{const els=[...document.querySelectorAll('.shopee-product-rating__main,[class*="review-item"],[class*="comment-item"],[data-e2e*="review"]')];const revs=els.map(e=>{const t=(e.innerText||'').replace(/\\s+/g,' ').trim();const stars=e.querySelectorAll('svg.icon-rating-solid,[class*="star-fill"]').length||5;return {rating:Math.min(5,Math.max(1,stars)),text:t.slice(0,400)};}).filter(x=>x.text.length>6);if(!revs.length){alert('Hãy cuộn xuống phần Đánh giá của sản phẩm trước khi chạy!');return;}const r=await fetch('${apiBase}/api/review-ingest',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({product_name:document.title.split('|')[0].trim(),product_url:location.href,reviews:revs})});const d=await r.json();alert(d.success?'✅ Đã hút '+revs.length+' review! Điểm Tin Cậy: '+d.result.trust_score+'/100 ('+d.result.tier_label+')':'❌ Lỗi: '+d.error);})();`;
            try {
                await navigator.clipboard.writeText(script);
                alert('✅ Đã copy Script 1-Click!\n\nCách dùng trên Shopee / TikTok Shop:\n1. Mở trang sản phẩm & cuộn xuống phần Đánh giá.\n2. Bấm F12 -> Tab Console -> dán (Ctrl+V) và Enter.\n3. Toàn bộ review thật sẽ tự bắn thẳng về tool này & chấm điểm ngay!');
            } catch (e) {
                prompt('Copy script bên dưới:', script);
            }
        }

        function renderReviewAuditResult(r) {
            const box = document.getElementById('reviewResultBox');
            if (!box) return;
            box.style.display = 'block';

            const tierColors = {
                green: { bg: 'rgba(16, 185, 129, 0.14)', border: '#10b981', text: '#059669' },
                yellow: { bg: 'rgba(245, 158, 11, 0.14)', border: '#f59e0b', text: '#d97706' },
                red: { bg: 'rgba(239, 68, 68, 0.14)', border: '#ef4444', text: '#dc2626' }
            };
            const c = tierColors[r.tier] || tierColors.yellow;
            const comp = r.components || {};
            const st = r.stats || {};
            const capsHtml = (r.applied_caps && r.applied_caps.length)
                ? `<div style="margin-top:8px; padding:8px 12px; border-radius:8px; background:rgba(239,68,68,0.1); border:1px solid rgba(239,68,68,0.3); font-size:12px; color:#dc2626; font-weight:700;">⚠️ Ngưỡng trần đã áp dụng: ${r.applied_caps.map(escapeHtml).join(' | ')}</div>`
                : '';
            const sourceNoteHtml = r.source_note
                ? `<div style="margin-top:8px; padding:8px 12px; border-radius:8px; background:rgba(56,189,248,0.1); border:1px solid rgba(56,189,248,0.3); font-size:12px; color:var(--text-main);">ℹ️ <b>Nguồn dữ liệu:</b> ${escapeHtml(r.source_note)}</div>`
                : '';

            const reasonsHtml = (r.top_reasons || []).map(it => {
                const badgeColor = it.type === 'defect' ? '#ef4444' : (it.type === 'flag' ? '#f59e0b' : '#64748b');
                return `<div style="display:flex; justify-content:space-between; align-items:center; padding:6px 10px; border-radius:8px; background:var(--bg-input); border-left:3px solid ${badgeColor}; font-size:12.5px;">
                    <span>${escapeHtml(it.label)}</span>
                    <b style="color:${badgeColor};">${it.count} lượt</b>
                </div>`;
            }).join('');

            const evDefects = ((r.evidence && r.evidence.defects) || []).map(q =>
                `<div style="padding:8px 10px; border-radius:8px; background:var(--bg-input); border-left:3px solid #ef4444; font-size:12px;">
                    <span style="font-weight:800; color:#ef4444;">${q.rating}★ [${escapeHtml(q.tag)}]</span> ${q.date ? `<span style="color:var(--text-muted);">(${escapeHtml(q.date)})</span>` : ''}
                    <div style="margin-top:3px; color:var(--text-main);">"${escapeHtml(q.quote)}"</div>
                </div>`
            ).join('');

            const evPraise = ((r.evidence && r.evidence.praise) || []).map(q =>
                `<div style="padding:8px 10px; border-radius:8px; background:var(--bg-input); border-left:3px solid #10b981; font-size:12px;">
                    <span style="font-weight:800; color:#059669;">${q.rating}★ [Khen thật]</span> ${q.date ? `<span style="color:var(--text-muted);">(${escapeHtml(q.date)})</span>` : ''}
                    <div style="margin-top:3px; color:var(--text-main);">"${escapeHtml(q.quote)}"</div>
                </div>`
            ).join('');

            const evFlags = ((r.evidence && r.evidence.flagged_5star) || []).map(q =>
                `<div style="padding:8px 10px; border-radius:8px; background:var(--bg-input); border-left:3px solid #f59e0b; font-size:12px;">
                    <span style="font-weight:800; color:#d97706;">${q.rating}★ [${escapeHtml(q.tag)}]</span> ${q.date ? `<span style="color:var(--text-muted);">(${escapeHtml(q.date)})</span>` : ''}
                    <div style="margin-top:3px; color:var(--text-main);">"${escapeHtml(q.quote)}"</div>
                </div>`
            ).join('');

            const bar = (label, val, weight) => `
                <div style="background:var(--bg-input); padding:10px 12px; border-radius:10px; border:1px solid var(--border);">
                    <div style="display:flex; justify-content:space-between; font-size:11.5px; font-weight:700; margin-bottom:5px;">
                        <span>${label} (${weight})</span><span>${val}/100</span>
                    </div>
                    <div style="height:6px; border-radius:99px; background:rgba(148,163,184,0.25); overflow:hidden;">
                        <div style="width:${Math.min(100, Math.max(0, val))}%; height:100%; background:${val >= 75 ? '#10b981' : (val >= 50 ? '#f59e0b' : '#ef4444')};"></div>
                    </div>
                </div>`;

            const stg = (r.ai_strategy && r.ai_strategy.verdict) ? r.ai_strategy : null;
            let aiStrategyHtml = '';
            if (stg) {
                const vUpper = String(stg.verdict || '').toUpperCase();
                const vStyle = vUpper.includes('KHÔNG')
                    ? { bg: 'rgba(239,68,68,0.12)', border: '#ef4444', text: '#dc2626', icon: '🔴' }
                    : (vUpper.includes('NÊN')
                        ? { bg: 'rgba(16,185,129,0.12)', border: '#10b981', text: '#059669', icon: '🟢' }
                        : { bg: 'rgba(245,158,11,0.12)', border: '#f59e0b', text: '#d97706', icon: '🟡' });
                const strengthsLi = (stg.strengths || []).map(x => `<li style="margin-bottom:4px;">${escapeHtml(x)}</li>`).join('');
                const improvementsLi = (stg.improvements || []).map(x => `<li style="margin-bottom:4px;">${escapeHtml(x)}</li>`).join('');
                const angleHtml = stg.copy_angle
                    ? `<div style="margin-top:10px; padding:8px 12px; border-radius:8px; background:rgba(56,189,248,0.1); border:1px solid rgba(56,189,248,0.3); font-size:12.5px;"><b>🎯 Góc bán hàng / USP thắng đối thủ:</b> ${escapeHtml(stg.copy_angle)}</div>`
                    : '';
                const safeProdDone = escapeHtml(r.product_name || '').replace(/'/g, '');
                aiStrategyHtml = `
                    <div style="margin-top:12px; padding:14px 16px; border-radius:12px; background:${vStyle.bg}; border:1.5px solid ${vStyle.border};">
                        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:8px;">
                            <div style="font-size:13.5px; font-weight:900; color:${vStyle.text};">
                                ${vStyle.icon} ĐỀ XUẤT AI (MCP): ${escapeHtml(stg.verdict)} ${stg.verdict_score ? `(${stg.verdict_score}/10)` : ''}
                            </div>
                            <div style="display:flex; align-items:center; gap:8px;">
                                <span style="font-size:11px; color:var(--text-muted);">${escapeHtml(stg.analyzed_at || '')}</span>
                                <button class="btn btn-secondary" onclick="copyReviewStrategyCmd('${safeProdDone}', this)" style="width:auto; padding:4px 10px; font-size:11px; font-weight:700;">📋 Copy Prompt Reup Insight</button>
                            </div>
                        </div>
                        <div style="font-size:12.5px; font-weight:600; color:var(--text-main); margin-bottom:10px;">${escapeHtml(stg.verdict_reason || '')}</div>
                        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(250px, 1fr)); gap:12px;">
                            <div style="background:var(--bg-card); padding:10px 12px; border-radius:8px; border:1px solid var(--border);">
                                <div style="font-size:12px; font-weight:800; color:#059669; margin-bottom:6px;">💪 ĐIỂM MẠNH CẦN GIỮ (Từ bình luận khen thật)</div>
                                <ul style="margin:0; padding-left:18px; font-size:12px; color:var(--text-main);">${strengthsLi || '<li>Chưa có dữ liệu</li>'}</ul>
                            </div>
                            <div style="background:var(--bg-card); padding:10px 12px; border-radius:8px; border:1px solid var(--border);">
                                <div style="font-size:12px; font-weight:800; color:#dc2626; margin-bottom:6px;">🛠️ CẦN KHẮC PHỤC ĐỂ THẮNG ĐỐI THỦ (Từ bình luận chê)</div>
                                <ul style="margin:0; padding-left:18px; font-size:12px; color:var(--text-main);">${improvementsLi || '<li>Chưa có dữ liệu</li>'}</ul>
                            </div>
                        </div>
                        ${angleHtml}
                    </div>`;
            } else {
                const safeProd = escapeHtml(r.product_name || '').replace(/'/g, '');
                aiStrategyHtml = `
                    <div style="margin-top:12px; padding:12px 14px; border-radius:10px; background:rgba(56,189,248,0.08); border:1.5px dashed rgba(56,189,248,0.45); font-size:12.5px; color:var(--text-main); display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
                        <span>🤖 <b>Chưa có AI đánh giá chiến lược (Điểm mạnh / Cần khắc phục / Nên copy làm hay không)</b></span>
                        <button class="btn btn-primary" onclick="copyReviewStrategyCmd('${safeProd}', this)" style="width:auto; padding:6px 14px; font-size:12px; font-weight:800;">
                            📋 Copy Lệnh Phân Tích AI (MCP)
                        </button>
                    </div>`;
            }

            box.innerHTML = `
                <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; padding-bottom:12px; border-bottom:1px solid var(--border);">
                    <div>
                        <div style="font-size:15px; font-weight:800; color:var(--text-main);">${escapeHtml(r.product_name)} <span style="font-size:11px; padding:2px 8px; border-radius:12px; background:rgba(56,189,248,0.15); color:var(--accent-blue);">${escapeHtml(r.platform)}</span></div>
                        <div style="font-size:12px; color:var(--text-muted); margin-top:4px;">
                            Tổng: <b>${st.total_reviews || 0}</b> review | Chê thật: <b style="color:#ef4444;">${st.real_defect_count || 0}</b> (Lỗi nặng: <b>${st.severe_count || 0}</b>) | Cờ 5★ bất thường: <b style="color:#d97706;">${st.flagged_5star_count || 0}</b> | Giao hàng (tách riêng): <b>${st.shipping_count || 0}</b>
                        </div>
                    </div>
                    <div style="padding:10px 18px; border-radius:12px; background:${c.bg}; border:2px solid ${c.border}; text-align:center; min-width:160px;">
                        <div style="font-size:28px; font-weight:900; color:${c.text}; line-height:1;">${r.trust_score}<span style="font-size:13px; opacity:0.8;">/100</span></div>
                        <div style="font-size:11.5px; font-weight:800; color:${c.text}; margin-top:4px;">${escapeHtml(r.tier_label)}</div>
                    </div>
                </div>
                ${aiStrategyHtml}
                ${sourceNoteHtml}
                ${capsHtml}
                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(170px, 1fr)); gap:10px; margin-top:12px;">
                    ${bar('Chất lượng thật', comp.quality ?? 0, '40%')}
                    ${bar('Độ sạch đánh giá', comp.cleanliness ?? 0, '25%')}
                    ${bar('Uy tín Shop', comp.shop ?? 0, '20%')}
                    ${bar('Độ ổn định', comp.stability ?? 0, '15%')}
                </div>
                <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(260px, 1fr)); gap:14px; margin-top:14px;">
                    <div>
                        <div style="font-size:12.5px; font-weight:800; margin-bottom:8px; color:#ef4444;">👎 LỜI CHÊ THẬT (1–3★ LỖI SẢN PHẨM)</div>
                        <div style="display:flex; flex-direction:column; gap:6px; max-height:260px; overflow-y:auto;">${evDefects || '<span style="font-size:12px;color:var(--text-muted);">Không có lời chê lỗi sản phẩm.</span>'}</div>
                    </div>
                    <div>
                        <div style="font-size:12.5px; font-weight:800; margin-bottom:8px; color:#059669;">👍 LỜI KHEN THẬT (4–5★ SẠCH)</div>
                        <div style="display:flex; flex-direction:column; gap:6px; max-height:260px; overflow-y:auto;">${evPraise || '<span style="font-size:12px;color:var(--text-muted);">Chưa có trích dẫn khen thật (hãy bấm Soi lại để tách thêm cột Khen thật).</span>'}</div>
                    </div>
                    <div>
                        <div style="font-size:12.5px; font-weight:800; margin-bottom:8px; color:#d97706;">🚩 CỜ 5★ ẢO & LÝ DO TRỪ ĐIỂM</div>
                        <div style="display:flex; flex-direction:column; gap:6px; margin-bottom:8px;">${reasonsHtml}</div>
                        <div style="display:flex; flex-direction:column; gap:6px; max-height:180px; overflow-y:auto;">${evFlags || '<span style="font-size:12px;color:var(--text-muted);">Không có cờ 5★ bất thường.</span>'}</div>
                    </div>
                </div>`;
        }

        let _cachedReviewAudits = [];

        function viewReviewAuditDetail(id) {
            const item = _cachedReviewAudits.find(x => x.id === id);
            if (!item) return;
            const normalized = {
                product_name: item.product_name,
                product_url: item.product_url,
                platform: item.platform,
                trust_score: item.trust_score,
                tier: item.tier,
                tier_label: item.tier_label,
                applied_caps: item.applied_caps || [],
                components: item.components || {},
                stats: {
                    total_reviews: item.total_reviews,
                    real_defect_count: item.real_defect_count,
                    severe_count: item.severe_count,
                    shipping_count: item.shipping_count,
                    flagged_5star_count: item.flagged_5star_count,
                },
                top_reasons: item.reasons || [],
                evidence: item.evidence || {},
                ai_strategy: item.ai_strategy || {},
            };
            renderReviewAuditResult(normalized);
            const box = document.getElementById('reviewResultBox');
            if (box) box.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }

        async function loadReviewHistory() {
            try {
                if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.get_review_audits) return;
                const list = await window.pywebview.api.get_review_audits(30, '');
                _cachedReviewAudits = Array.isArray(list) ? list : [];
                const container = document.getElementById('reviewHistoryList');
                if (!container) return;
                if (_cachedReviewAudits.length === 0) {
                    container.innerHTML = '<div style="font-size:12.5px; color:var(--text-muted);">Chưa có bản soi review nào. Hãy dán link Shopee/TikTok Shop hoặc bấm "Nạp Dữ Liệu Mẫu Thử Ngay"!</div>';
                    return;
                }
                container.innerHTML = _cachedReviewAudits.map(item => {
                    const color = item.tier === 'green' ? '#10b981' : (item.tier === 'red' ? '#ef4444' : '#f59e0b');
                    const aiNote = item.ai_notes ? `<div style="margin-top:6px; padding:6px 10px; border-radius:6px; background:rgba(56,189,248,0.1); font-size:12px; color:var(--text-main);"><b>🤖 Phân tích IDE:</b> ${escapeHtml(item.ai_notes)}</div>` : '';
                    return `<div style="padding:12px 14px; border-radius:10px; background:var(--bg-input); border:1px solid var(--border); display:flex; justify-content:space-between; align-items:flex-start; gap:12px; flex-wrap:wrap;">
                        <div style="flex:1; min-width:220px; cursor:pointer;" onclick="viewReviewAuditDetail(${item.id})" title="Bấm để xem chi tiết nội dung Khen / Chê">
                            <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                                <span style="font-weight:900; font-size:14px; color:${color}; padding:2px 8px; border-radius:8px; border:1px solid ${color};">${item.trust_score}/100</span>
                                <span style="font-weight:800; font-size:13.5px; color:var(--text-main);">${escapeHtml(item.product_name)}</span>
                                <span style="font-size:11px; color:var(--accent-blue); font-weight:700;">[${escapeHtml(item.platform)}]</span>
                            </div>
                            <div style="font-size:11.5px; color:var(--text-muted); margin-top:4px;">
                                #${item.id} • ${item.total_reviews} review • Chê thật: ${item.real_defect_count} • Cờ 5★: ${item.flagged_5star_count} • Giao hàng: ${item.shipping_count} • ${escapeHtml(item.created_at || '')}
                            </div>
                            ${aiNote}
                        </div>
                        <div style="display:flex; gap:6px; align-items:center;">
                            <button class="btn btn-primary" onclick="viewReviewAuditDetail(${item.id})" style="width:auto; font-size:11.5px; padding:5px 12px; font-weight:800;">👁️ Xem Khen / Chê</button>
                            <button class="btn btn-secondary" onclick="deleteReviewAuditItem(${item.id})" style="width:auto; font-size:11px; padding:4px 10px; color:var(--danger); border-color:rgba(239,68,68,0.3);">🗑️ Xóa</button>
                        </div>
                    </div>`;
                }).join('');

                // Tự động mở sẵn chi tiết bản soi mới nhất nếu khung kết quả đang ẩn
                const box = document.getElementById('reviewResultBox');
                if (box && box.style.display === 'none' && _cachedReviewAudits.length > 0) {
                    viewReviewAuditDetail(_cachedReviewAudits[0].id);
                }
            } catch (err) {
                console.error('Lỗi tải lịch sử soi review:', err);
            }
        }

        async function deleteReviewAuditItem(id) {
            if (!confirm('Xóa bản soi review #' + id + '?')) return;
            await window.pywebview.api.delete_review_audit(id);
            await loadReviewHistory();
        }

        async function copyReviewMcpPrompt() {
            const cmd = 'Dùng công cụ hunter_query_review_audits để đọc bản Soi Review mới nhất, phân tích top 3 nỗi đau khách hàng 1-3 sao của đối thủ, đề xuất góc bán hàng/content khắc phục lỗi đó và lưu nhận định lại vào SQLite.';
            try {
                await navigator.clipboard.writeText(cmd);
                alert('✅ Đã copy lệnh MCP! Dán vào khung chat Antigravity IDE bất kỳ máy nào để phân tích sâu.');
            } catch (e) {
                prompt('Copy lệnh MCP bên dưới:', cmd);
            }
        }

        // ============================================================
        // TAB 5: NGHIÊN CỨU TỪ KHÓA SẢN PHẨM THUỐC SỈ (THUOCSI.VN)
        // ============================================================
        let tsPollTimer = null;

        async function initThuocsiTab() {
            await refreshThuocsiAccountStatus();
            await loadThuocsiResults();
        }

        function toggleThuocsiLoginBox() {
            const box = document.getElementById('tsLoginBox');
            if (box) box.style.display = (box.style.display === 'none' ? 'block' : 'none');
        }

        async function refreshThuocsiAccountStatus() {
            try {
                const st = await window.pywebview.api.get_thuocsi_account_status();
                const badge = document.getElementById('tsAuthStatus');
                if (!badge || !st) return;
                if (st.username) {
                    const uEl = document.getElementById('tsInputUser');
                    if (uEl && !uEl.value) uEl.value = st.username;
                }
                if (st.has_token && st.username) {
                    badge.textContent = `🟢 Đã đăng nhập: ${st.username} (Auto-Relogin ON)`;
                    badge.style.color = '#059669';
                    badge.style.background = 'rgba(16,185,129,0.14)';
                } else if (st.username) {
                    badge.textContent = `🟡 Đã lưu TK ${st.username} (Sẽ tự đăng nhập khi quét)`;
                    badge.style.color = '#d97706';
                    badge.style.background = 'rgba(245,158,11,0.14)';
                } else {
                    badge.textContent = '🔴 Chưa đăng nhập Thuốc Sỉ';
                    badge.style.color = '#dc2626';
                    badge.style.background = 'rgba(239,68,68,0.14)';
                }
            } catch (e) {}
        }

        async function loginThuocsiNow() {
            const u = (document.getElementById('tsInputUser').value || '').trim();
            const p = (document.getElementById('tsInputPass').value || '').trim();
            if (!u || !p) {
                alert('Vui lòng nhập đầy đủ Số điện thoại và Mật khẩu Thuốc Sỉ!');
                return;
            }
            const btn = document.getElementById('btnTsLogin');
            btn.disabled = true;
            btn.textContent = '⏳ Đang đăng nhập...';
            try {
                const res = await window.pywebview.api.login_thuocsi_account(u, p);
                if (res && res.success) {
                    alert('✅ ' + (res.message || 'Đăng nhập Thuốc Sỉ thành công!'));
                    document.getElementById('tsLoginBox').style.display = 'none';
                    await refreshThuocsiAccountStatus();
                } else {
                    alert('❌ ' + ((res && res.error) || 'Đăng nhập thất bại!'));
                }
            } catch (err) {
                alert('Lỗi đăng nhập Thuốc Sỉ: ' + err);
            } finally {
                btn.disabled = false;
                btn.textContent = '🔑 Đăng Nhập & Lưu Phiên';
            }
        }

        async function startThuocsiBatchScan() {
            const catUrl = (document.getElementById('tsInputCategoryUrl').value || 'https://thuocsi.vn/products?tag=VDCL').trim();
            const batchSize = parseInt(document.getElementById('tsSelectBatchSize').value || '20', 10);
            const useSerper = document.getElementById('tsChkSerper').checked;

            const btn = document.getElementById('btnStartThuocsi');
            btn.disabled = true;
            btn.textContent = `⏳ Đang bốc ${batchSize} SP mới...`;
            const logBox = document.getElementById('tsLiveLogBox');
            if (logBox) {
                logBox.style.display = 'block';
                logBox.textContent = '🚀 Đang kết nối Thuốc Sỉ & khởi động đợt quét mới...\n';
            }

            try {
                const started = await window.pywebview.api.start_thuocsi_batch(catUrl, batchSize, useSerper);
                if (!started || !started.success) {
                    alert((started && started.error) || 'Không thể khởi chạy đợt quét Thuốc Sỉ.');
                    btn.disabled = false;
                    btn.textContent = '🚀 BỐC & NGHIÊN CỨU ĐỢT TIẾP THEO';
                    return;
                }
                if (tsPollTimer) clearInterval(tsPollTimer);
                tsPollTimer = setInterval(pollThuocsiProgress, 1200);
            } catch (err) {
                alert('Lỗi chạy quét Thuốc Sỉ: ' + err);
                btn.disabled = false;
                btn.textContent = '🚀 BỐC & NGHIÊN CỨU ĐỢT TIẾP THEO';
            }
        }

        let _tsCachedItems = [];
        let _tsTotalCatalog = 7427;
        let _tsUiPage = 1;
        let _tsUiTotalPages = 1;
        const _tsUiPageSize = 50;

        function toggleThuocsiLog() {
            const box = document.getElementById('tsLiveLogBox');
            if (box) box.style.display = (box.style.display === 'none' ? 'block' : 'none');
        }

        function setThuocsiVerdictFilter(verdict, btnEl) {
            const hidden = document.getElementById('tsFilterVerdict');
            if (hidden) hidden.value = verdict;
            document.querySelectorAll('.ts-filter-pill').forEach(b => b.classList.remove('active'));
            if (btnEl) btnEl.classList.add('active');
            loadThuocsiResults(1);
        }

        function changeThuocsiPage(delta) {
            const next = _tsUiPage + delta;
            if (next < 1 || next > _tsUiTotalPages) return;
            loadThuocsiResults(next);
        }

        async function toggleThuocsiSelectItem(sku, currentSelected) {
            try {
                await window.pywebview.api.toggle_thuocsi_selected(sku, !currentSelected);
                await loadThuocsiResults(_tsUiPage);
            } catch (e) {
                alert('Lỗi cập nhật trạng thái chọn: ' + e);
            }
        }

        async function pollThuocsiProgress() {
            try {
                const st = await window.pywebview.api.get_thuocsi_run_status();
                const logBox = document.getElementById('tsLiveLogBox');
                const toggleBtn = document.getElementById('btnTsToggleLog');
                if (logBox && Array.isArray(st.logs)) {
                    logBox.textContent = st.logs.join('\n');
                    logBox.scrollTop = logBox.scrollHeight;
                    if (toggleBtn && st.logs.length > 0) toggleBtn.style.display = 'inline-block';
                }
                if (st.total_catalog > 0) {
                    _tsTotalCatalog = st.total_catalog;
                }
                await loadThuocsiResults(_tsUiPage);
                if (!st.running) {
                    clearInterval(tsPollTimer);
                    tsPollTimer = null;
                    const btn = document.getElementById('btnStartThuocsi');
                    if (btn) {
                        btn.disabled = false;
                        btn.textContent = '🚀 BỐC & NGHIÊN CỨU ĐỢT TIẾP THEO';
                    }
                    if (logBox) logBox.style.display = 'none';
                    await refreshThuocsiAccountStatus();
                }
            } catch (e) {}
        }

        async function loadThuocsiResults(targetPage = null) {
            try {
                if (targetPage !== null && targetPage >= 1) _tsUiPage = targetPage;
                const catUrl = (document.getElementById('tsInputCategoryUrl')?.value || 'https://thuocsi.vn/products?tag=VDCL').trim();
                const verdict = document.getElementById('tsFilterVerdict')?.value || 'all';
                const search = (document.getElementById('tsSearchInput')?.value || '').trim();
                const sortBy = document.getElementById('tsSortBy')?.value || 'score_desc';
                const data = await window.pywebview.api.get_thuocsi_dashboard(catUrl, verdict, search, _tsUiPage, _tsUiPageSize, sortBy);
                if (!data) return;

                const s = data.stats || {};
                const scanned = s.total_scanned || 0;
                const setTxt = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
                setTxt('tsScanned', scanned.toLocaleString());
                setTxt('tsShouldSell', (s.should_sell || 0).toLocaleString());
                setTxt('tsConsider', (s.consider || 0).toLocaleString());
                setTxt('tsSkip', (s.skip_count || 0).toLocaleString());
                setTxt('tsPage', '#' + (s.max_page || 1));

                setTxt('tsPillAll', scanned.toLocaleString());
                setTxt('tsPillSell', (s.should_sell || 0).toLocaleString());
                setTxt('tsPillConsider', (s.consider || 0).toLocaleString());
                setTxt('tsPillSkip', (s.skip_count || 0).toLocaleString());
                setTxt('tsPillSelected', (s.selected_count || 0).toLocaleString());

                const pct = _tsTotalCatalog > 0 ? Math.min(100, (scanned / _tsTotalCatalog) * 100) : 0;
                const fill = document.getElementById('tsProgressBarFill');
                if (fill) fill.style.width = Math.max(pct, scanned > 0 ? 1.5 : 0) + '%';
                setTxt('tsCatalogBadge', `${scanned.toLocaleString()} / ${_tsTotalCatalog.toLocaleString()} SP (${pct.toFixed(1)}%)`);

                const totalMatched = data.total_matched || 0;
                _tsUiTotalPages = Math.max(1, Math.ceil(totalMatched / _tsUiPageSize));
                if (_tsUiPage > _tsUiTotalPages) _tsUiPage = _tsUiTotalPages;
                const startIdx = totalMatched > 0 ? ((_tsUiPage - 1) * _tsUiPageSize + 1) : 0;
                const endIdx = Math.min(totalMatched, _tsUiPage * _tsUiPageSize);
                setTxt('tsPageInfo', `Hiển thị ${startIdx}–${endIdx} / ${totalMatched.toLocaleString()} sản phẩm`);
                setTxt('tsPageNumBadge', `Trang ${_tsUiPage} / ${_tsUiTotalPages}`);
                const prevB = document.getElementById('btnTsPrevPage');
                const nextB = document.getElementById('btnTsNextPage');
                if (prevB) prevB.disabled = _tsUiPage <= 1;
                if (nextB) nextB.disabled = _tsUiPage >= _tsUiTotalPages;

                _tsCachedItems = data.items || [];
                renderThuocsiTable();
            } catch (e) {
                console.error('Lỗi tải kết quả Thuốc Sỉ:', e);
            }
        }

        function renderThuocsiTable() {
            const container = document.getElementById('tsResultsContainer');
            if (!container) return;
            if (!_tsCachedItems || _tsCachedItems.length === 0) {
                container.innerHTML = '<tr><td colspan="5" style="text-align:center; padding: 28px; color: var(--text-muted);">Chưa có sản phẩm nào khớp bộ lọc. Hãy bấm <b>🚀 BỐC & NGHIÊN CỨU ĐỢT TIẾP THEO</b>!</td></tr>';
                return;
            }

            container.innerHTML = _tsCachedItems.map(it => {
                const v = it.verdict || 'CÂN NHẮC';
                const vCls = v === 'NÊN BÁN' ? 'ts-verdict-sell' : (v === 'BỎ QUA' ? 'ts-verdict-skip' : 'ts-verdict-consider');
                const vIcon = v === 'NÊN BÁN' ? '🟢' : (v === 'BỎ QUA' ? '🔴' : '🟡');
                const aiTag = it.ai_verdict_done ? '<div style="font-size:10px; margin-top:4px; color:var(--accent-blue); font-weight:800;">🤖 AI MCP</div>' : '';

                const stock = String(it.stock_status || '').toUpperCase();
                let stockBadge = '';
                if (stock === 'OUT_OF_STOCK' || stock === 'SUSPENDED') {
                    stockBadge = ' <span style="font-size:10px; padding:1px 6px; border-radius:6px; background:rgba(239,68,68,0.14); color:#dc2626; font-weight:800;">Hết hàng</span>';
                } else if (stock === 'LIMIT') {
                    stockBadge = ' <span style="font-size:10px; padding:1px 6px; border-radius:6px; background:rgba(245,158,11,0.14); color:#d97706; font-weight:800;">Giới hạn SL</span>';
                }

                const thumbHtml = it.image_url
                    ? `<img class="ts-thumb" src="${escapeHtml(it.image_url)}" alt="" onerror="this.style.display='none'">`
                    : `<div class="ts-thumb-fallback">💊</div>`;

                const suggPct = Math.min(100, Math.round(((it.suggest_count || 0) / 18) * 100));
                const barCol = v === 'NÊN BÁN' ? '#10b981' : (v === 'BỎ QUA' ? '#ef4444' : '#f59e0b');
                const suggs = (it.suggest_samples || []).slice(0, 4).map(x => `<span class="ts-sugg-tag">${escapeHtml(x)}</span>`).join('');
                const safeCopyName = escapeHtml(it.original_name || '').replace(/'/g, '');
                const safeSku = escapeHtml(it.sku || '').replace(/'/g, '');
                const isSel = !!it.is_selected;
                const selBtnStyle = isSel
                    ? 'background:#10b981; color:#fff; border-color:#10b981;'
                    : '';

                return `<tr>
                    <td style="vertical-align: middle;">
                        <div class="ts-verdict-box ${vCls}">
                            <div class="ts-score-num">${it.demand_score}/10</div>
                            <div class="ts-score-lbl">${vIcon} ${escapeHtml(v)}</div>
                        </div>
                        ${aiTag}
                    </td>
                    <td>
                        <div class="ts-prod-cell">
                            ${thumbHtml}
                            <div>
                                <a class="ts-prod-name" href="${escapeHtml(it.product_url)}" target="_blank">${escapeHtml(it.original_name)}${stockBadge}</a>
                                <div class="ts-prod-meta">
                                    🏢 ${escapeHtml(it.seller_name || 'N/A')} &nbsp;•&nbsp; 📄 Trang <b>#${it.page_number}</b><br>
                                    🔖 SKU: <code>${escapeHtml(it.sku)}</code>
                                </div>
                            </div>
                        </div>
                    </td>
                    <td>
                        <div style="font-weight:800; color:var(--accent-blue); font-size:12.5px; margin-bottom:5px;">🔍 ${escapeHtml(it.search_keyword)}</div>
                        <div style="height:6px; border-radius:99px; background:rgba(148,163,184,0.22); overflow:hidden; margin-bottom:5px;">
                            <div style="width:${suggPct}%; height:100%; background:${barCol};"></div>
                        </div>
                        <div style="font-size:11.5px; color:var(--text-muted);">
                            Google: <b style="color:var(--text-main);">${it.suggest_count}</b> gợi ý &nbsp;•&nbsp; Mua/Giá: <b style="color:var(--primary);">${it.commercial_suggest_count}</b>
                        </div>
                    </td>
                    <td>
                        <div style="font-size:12px; color:var(--text-main); line-height:1.4; margin-bottom:5px;">${escapeHtml(it.reason || '')}</div>
                        <div>${suggs}</div>
                    </td>
                    <td style="text-align:right; white-space:nowrap; vertical-align: middle;">
                        <div style="display:flex; flex-direction:column; gap:5px; align-items:flex-end;">
                            <button class="ts-action-btn" style="${selBtnStyle}" onclick="toggleThuocsiSelectItem('${safeSku}', ${isSel})">${isSel ? '✅ Đã chọn' : '⭐ Chọn bán'}</button>
                            <button class="ts-action-btn" onclick="copyTextSafe('${safeCopyName}', this)">📋 Copy tên</button>
                            <a class="ts-action-btn" href="${escapeHtml(it.product_url)}" target="_blank">🔗 Xem SP ↗</a>
                        </div>
                    </td>
                </tr>`;
            }).join('');
        }

        async function exportThuocsiCsvNow() {
            const catUrl = (document.getElementById('tsInputCategoryUrl').value || 'https://thuocsi.vn/products?tag=VDCL').trim();
            const verdict = document.getElementById('tsFilterVerdict').value || 'all';
            try {
                const res = await window.pywebview.api.export_thuocsi_report(catUrl, verdict);
                if (res && res.filename) {
                    const a = document.createElement('a');
                    a.href = '/api/download/' + encodeURIComponent(res.filename);
                    a.download = res.filename;
                    document.body.appendChild(a);
                    a.click();
                    document.body.removeChild(a);
                    alert(`✅ Đã xuất ${res.count} sản phẩm Thuốc Sỉ ra file ${res.filename}!`);
                }
            } catch (err) {
                alert('Lỗi xuất CSV Thuốc Sỉ: ' + err);
            }
        }

        function copyThuocsiMcpCmd(btnEl) {
            const cmd = 'Dùng MCP keyword-hunter gọi hunter_query_thuocsi_products(only_unreviewed=true, limit=30). Nếu chưa có sản phẩm mới chờ duyệt thì gọi luôn hunter_trigger_thuocsi_batch(batch_size=20) để máy chủ tự bốc thêm 20 SP Thực phẩm chức năng mới từ Thuốc Sỉ (không trùng), sau đó đánh giá sâu nhu cầu thị trường/biên lợi nhuận, chốt NÊN BÁN / CÂN NHẮC / BỎ QUA và gọi hunter_submit_thuocsi_verdicts lưu ngược về Web.';
            copyTextSafe(cmd, btnEl);
        }

        async function resetThuocsiCategoryNow() {
            const catUrl = (document.getElementById('tsInputCategoryUrl').value || 'https://thuocsi.vn/products?tag=VDCL').trim();
            if (!confirm('Xóa toàn bộ lịch sử sản phẩm đã quét trong danh mục này để quét lại từ Trang 1?')) return;
            await window.pywebview.api.reset_thuocsi_data(catUrl);
            await loadThuocsiResults();
        }

        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', () => { startApp(); loadMcpEndpointInfo(); });
        } else {
            startApp();
            loadMcpEndpointInfo();
        }
    </script>
</body>
</html>
"""

class WebviewAPI:
    """Cầu nối Python cung cấp cho JavaScript gọi trực tiếp qua Webview2."""
    def __init__(self):
        self._window = None
        self._is_pipeline_running = False
        self._finished_info = None

    def get_research_topics(self):
        """Lấy danh sách tất cả các ngành hàng / chủ đề nghiên cứu (chủ đề mặc định khóa cứng xếp trước)."""
        return get_research_topics()

    def add_research_topic(self, name, description="", seed_keywords="", filter_keywords="", ai_role_prompt=""):
        """Tạo chủ đề nghiên cứu mới do admin tùy biến."""
        try:
            topic = create_research_topic(
                name=name,
                description=description,
                seed_keywords=seed_keywords,
                filter_keywords=filter_keywords,
                ai_role_prompt=ai_role_prompt
            )
            return {"success": True, "topic": topic}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def update_research_topic(self, topic_id, name, description="", seed_keywords="", filter_keywords="", ai_role_prompt=""):
        """Cập nhật thông tin chủ đề nghiên cứu."""
        try:
            ok = update_research_topic(
                topic_id=topic_id,
                name=name,
                description=description,
                seed_keywords=seed_keywords,
                filter_keywords=filter_keywords,
                ai_role_prompt=ai_role_prompt
            )
            return {"success": ok}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def delete_research_topic(self, topic_id):
        """Xóa chủ đề nghiên cứu (chặn tuyệt đối việc xóa 2 chủ đề khóa cứng)."""
        try:
            ok, msg = delete_research_topic(topic_id)
            return {"success": ok, "message": msg}
        except Exception as e:
            return {"success": False, "message": str(e)}

    def get_stats(self, session_id="all"):
        return get_stats(session_id=session_id)

    def get_topics(self):
        return get_all_topics()

    def delete_topic(self, session_id):
        return delete_session(session_id)

    def get_settings(self):
        return {
            "gemini_key": getattr(config, "GEMINI_API_KEY", ""),
            "gemini_model": getattr(config, "GEMINI_MODEL", "gemini-3.8-flash"),
            "serper_key": getattr(config, "SERPER_API_KEY", ""),
            "ai_mode": getattr(config, "AI_ANALYSIS_MODE", "antigravity_queue"),
            "db_path": getattr(config, "DATABASE_PATH", "product_opportunities.db")
        }

    def save_settings(self, gemini_key, gemini_model, serper_key, ai_mode="antigravity_queue"):
        config.save_env_config(
            gemini_key=gemini_key,
            gemini_model=gemini_model,
            serper_key=serper_key,
            ai_mode=ai_mode
        )
        return True

    def test_serper_connection(self, api_key=""):
        try:
            from pipeline.serp_fetcher import test_serper_connection
            return test_serper_connection(api_key)
        except Exception as e:
            return {"success": False, "message": f"Lỗi kiểm tra Serper: {e}"}

    def test_gemini_connection(self, api_key="", model=""):
        active_key = (api_key or config.GEMINI_API_KEY).strip()
        active_model = (model or config.GEMINI_MODEL or "gemini-3.8-flash").strip()
        if not active_key:
            return {"success": False, "message": "Vui lòng nhập Google Gemini API Key trước khi kiểm tra!"}
        try:
            from google import genai
            client = genai.Client(api_key=active_key)
            res = client.models.generate_content(
                model=active_model,
                contents="Hello, reply with 'OK' only."
            )
            reply = res.text.strip() if res and res.text else "OK"
            return {
                "success": True,
                "model": active_model,
                "message": f"Kết nối Gemini API thành công! Mô hình '{active_model}' hoạt động tốt."
            }
        except Exception as e:
            err_msg = str(e)
            if "API key not valid" in err_msg:
                err_msg = "API Key không hợp lệ. Vui lòng kiểm tra lại trên Google AI Studio!"
            elif "RESOURCE_EXHAUSTED" in err_msg:
                err_msg = "Khóa API đã hết hạn mức chi tiêu (429 RESOURCE_EXHAUSTED - Exceeded monthly spending cap). Vui lòng vào https://ai.studio/spend để tăng hạn mức hoặc tạo API Key mới từ Google AI Studio!"
            return {
                "success": False,
                "model": active_model,
                "message": f"Lỗi kết nối Gemini API: {err_msg}"
            }

    def get_opportunities(self, min_score=6.0, search_query="", session_id="all", search_intent="all"):
        return get_top_opportunities(
            min_score=min_score,
            limit=500,
            session_id=session_id,
            search_query=search_query,
            search_intent=search_intent
        )

    def pop_logs(self):
        return app_logger.pop_all()

    def check_pipeline_status(self):
        return {
            "is_running": self._is_pipeline_running,
            "finished_info": self._finished_info
        }

    def export_csv(self, session_id="all", topic_name=""):
        res = export_to_csv(session_id=session_id, topic_name=topic_name)
        try:
            import subprocess
            subprocess.Popen(f'explorer.exe /select,"{res["filepath"]}"')
        except Exception:
            pass
        return res

    def open_folder(self, folder_path=None):
        import subprocess
        target = folder_path or str(Path(config.BASE_DIR) / "Bao_Cao_Xuat")
        Path(target).mkdir(parents=True, exist_ok=True)
        subprocess.Popen(f'explorer.exe "{target}"')
        return True

    def open_file(self, file_path):
        try:
            os.startfile(file_path)
        except Exception:
            import subprocess
            subprocess.Popen(f'notepad.exe "{file_path}"')
        return True

    def reset_db(self):
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM raw_keywords;")
        cursor.execute("DELETE FROM product_opportunities;")
        conn.commit()
        conn.close()
        return True

    def start_pipeline(self, min_volume=1000, trend_hours=168, ai_limit=15, topic_mode="topic_1"):
        session_id = datetime.datetime.now().strftime("sess_%Y%m%d_%H%M%S")
        topic_info = get_research_topic_by_id(topic_mode)
        topic_short = topic_info["name"] if topic_info else ("Đồ Điện Tử Gia Dụng" if topic_mode == "topic_2" else "Da Liễu & Dược Mỹ Phẩm")
        topic = f"{topic_short} (Vol >= {int(min_volume):,} | {trend_hours}h)"

        self._is_pipeline_running = True
        self._finished_info = None

        def worker():
            class StdoutInterceptor:
                def write(self, s):
                    s_clean = s.rstrip()
                    if s_clean:
                        app_logger.log(s_clean)
                def flush(self):
                    pass

            old_out = sys.stdout
            sys.stdout = StdoutInterceptor()

            try:
                print("\n" + "=" * 60)
                print(f">>> BẮT ĐẦU CHẠY PIPELINE 4 TẦNG TỰ ĐỘNG - {topic_short.upper()} <<<")
                print(f"🔥 [NGUỒN GOOGLE TRENDS VN]: Lọc Volume >= {int(min_volume):,} | {trend_hours} giờ qua")
                print(f"📁 [CHỦ ĐỀ ĐỢT QUÉT]: {topic}")
                print("=" * 60 + "\n")
                
                # Tầng 1: Cào Google Trends VN + Deep Suggest Matrix
                harvest_all_raw_keywords(
                    min_volume=int(min_volume),
                    trend_hours=int(trend_hours),
                    topic_mode=topic_mode,
                    session_id=session_id,
                    topic=topic
                )
                # Tầng 2: Serper.dev thẩm định & Lọc theo ngành hàng đã chọn
                run_pre_filtering(session_id=session_id, topic_mode=topic_mode)
                # Tầng 3: Gemini 3.8 Flash R&D & Chấm điểm cơ hội
                run_gemini_analysis_batch(
                    limit=int(ai_limit),
                    api_key=config.GEMINI_API_KEY,
                    topic_mode=topic_mode,
                    session_id=session_id,
                    topic=topic
                )
                # Tầng 4: Lưu SQLite & Xuất CSV
                export_to_csv(session_id=session_id, topic_name=topic)
                print("\n[✓] HOÀN TẤT TOÀN BỘ PIPELINE 4 TẦNG THÀNH CÔNG!\n")
            except Exception as e:
                print(f"\n[!] LỖI THỰC THI: {e}\n")
            finally:
                sys.stdout = old_out
                self._is_pipeline_running = False
                self._finished_info = {"session_id": session_id, "topic": topic}

        threading.Thread(target=worker, daemon=True).start()
        return True

    def rename_topic(self, session_id, new_name):
        return rename_topic(session_id, new_name)

    def get_sample_reviews(self):
        from pipeline.review_auditor import SAMPLE_REVIEWS_TEXT
        return SAMPLE_REVIEWS_TEXT

    def audit_product_reviews(self, product_name, raw_reviews, product_url="", is_mall=False, shop_age_months=None):
        from pipeline.review_auditor import audit_from_url_or_text
        from database import save_review_audit
        age_val = None
        if shop_age_months is not None and str(shop_age_months).strip() != "":
            try:
                age_val = int(shop_age_months)
            except Exception:
                age_val = None
        res = audit_from_url_or_text(
            product_url=product_url,
            product_name=product_name,
            raw_reviews=raw_reviews,
            is_mall=bool(is_mall),
            shop_age_months=age_val,
        )
        if res.get("success"):
            res["audit_id"] = save_review_audit(res)
        return res

    def get_review_audits(self, limit=30, search=""):
        from database import get_review_audits
        return get_review_audits(limit=int(limit), search=str(search or ""))

    def delete_review_audit(self, audit_id):
        from database import delete_review_audit
        return delete_review_audit(int(audit_id))

    # ============================================================
    # API NGHIÊN CỨU TỪ KHÓA SẢN PHẨM THUỐC SỈ (THUOCSI.VN)
    # ============================================================
    def get_thuocsi_account_status(self):
        return {
            "username": getattr(config, "THUOCSI_USERNAME", ""),
            "has_token": bool(getattr(config, "THUOCSI_TOKEN", "")),
        }

    def login_thuocsi_account(self, username, password):
        from scrapers.thuocsi_client import ThuocsiClient
        client = ThuocsiClient()
        return client.login(username=str(username or ""), password=str(password or ""))

    def start_thuocsi_batch(self, category_url="https://thuocsi.vn/products?tag=VDCL", batch_size=20, use_serper=False):
        if getattr(self, "_ts_running", False):
            return {"success": False, "error": "Đang có 1 đợt bốc sản phẩm Thuốc Sỉ chạy ngầm. Vui lòng đợi hoàn tất!"}

        self._ts_running = True
        self._ts_logs = []
        self._ts_total_catalog = 0
        self._ts_last_result = None

        def worker():
            import builtins
            from pipeline.thuocsi_researcher import run_thuocsi_batch_research

            class TsStdoutCapture:
                def __init__(self, orig, buf):
                    self.orig = orig
                    self.buf = buf
                def write(self, s):
                    if self.orig:
                        try:
                            self.orig.write(s)
                        except Exception:
                            pass
                    s_clean = s.rstrip()
                    if s_clean:
                        self.buf.append(s_clean)
                        if len(self.buf) > 120:
                            del self.buf[:20]
                def flush(self):
                    pass

            old_out = sys.stdout
            sys.stdout = TsStdoutCapture(old_out, self._ts_logs)
            try:
                res = run_thuocsi_batch_research(
                    category_url=str(category_url or "https://thuocsi.vn/products?tag=VDCL"),
                    batch_size=int(batch_size or 20),
                    use_serper=bool(use_serper),
                )
                self._ts_last_result = res
                if res.get("total_catalog"):
                    self._ts_total_catalog = int(res["total_catalog"])
            except Exception as exc:
                self._ts_logs.append(f"[!] LỖI QUÉT THUỐC SỈ: {exc}")
                self._ts_last_result = {"success": False, "error": str(exc)}
            finally:
                sys.stdout = old_out
                self._ts_running = False

        threading.Thread(target=worker, daemon=True).start()
        return {"success": True}

    def get_thuocsi_run_status(self):
        return {
            "running": bool(getattr(self, "_ts_running", False)),
            "logs": list(getattr(self, "_ts_logs", []))[-60:],
            "total_catalog": int(getattr(self, "_ts_total_catalog", 0)),
            "last_result": getattr(self, "_ts_last_result", None),
        }

    def toggle_thuocsi_selected(self, sku, is_selected):
        from database import toggle_thuocsi_selected
        return toggle_thuocsi_selected(str(sku or ""), bool(is_selected))

    def get_thuocsi_dashboard(self, category_url="https://thuocsi.vn/products?tag=VDCL", verdict="all", search="", page=1, page_size=50, sort_by="score_desc"):
        from scrapers.thuocsi_client import parse_thuocsi_category
        from database import get_thuocsi_stats, get_thuocsi_products, count_thuocsi_products
        cat_tag = parse_thuocsi_category(category_url).get("label", "VDCL")
        safe_page = max(1, int(page or 1))
        safe_size = max(10, min(int(page_size or 50), 200))
        offset = (safe_page - 1) * safe_size
        only_sel = (str(verdict or "").lower() == "selected")
        return {
            "category_tag": cat_tag,
            "stats": get_thuocsi_stats(category_tag=cat_tag),
            "total_matched": count_thuocsi_products(category_tag=cat_tag, verdict=verdict, search=search, only_selected=only_sel),
            "page": safe_page,
            "page_size": safe_size,
            "items": get_thuocsi_products(
                category_tag=cat_tag,
                verdict=verdict,
                search=search,
                limit=safe_size,
                only_selected=only_sel,
                sort_by=str(sort_by or "score_desc"),
                offset=offset,
            ),
        }

    def export_thuocsi_report(self, category_url="https://thuocsi.vn/products?tag=VDCL", verdict="all"):
        from scrapers.thuocsi_client import parse_thuocsi_category
        from database import export_thuocsi_csv
        cat_tag = parse_thuocsi_category(category_url).get("label", "VDCL")
        return export_thuocsi_csv(category_tag=cat_tag, verdict="" if verdict == "all" else verdict)

    def reset_thuocsi_data(self, category_url="https://thuocsi.vn/products?tag=VDCL"):
        from scrapers.thuocsi_client import parse_thuocsi_category
        from database import reset_thuocsi_category
        cat_tag = parse_thuocsi_category(category_url).get("label", "VDCL")
        return {"deleted": reset_thuocsi_category(category_tag=cat_tag)}

    def start_deep_pipeline(self, seed_keyword, location="Vietnam", time_range="", target_count=100, ai_limit=25, traffic_priority="all"):
        session_id = datetime.datetime.now().strftime("deep_%Y%m%d_%H%M%S")
        self._is_pipeline_running = True
        self._finished_info = None

        def worker():
            class StdoutInterceptor:
                def write(self, s):
                    s_clean = s.rstrip()
                    if s_clean:
                        app_logger.log(s_clean)
                def flush(self):
                    pass

            old_out = sys.stdout
            sys.stdout = StdoutInterceptor()

            try:
                res = run_deep_keyword_pipeline(
                    seed_keyword=seed_keyword,
                    location=location,
                    time_range=time_range,
                    target_count=int(target_count),
                    ai_limit=int(ai_limit),
                    traffic_priority=traffic_priority,
                    session_id=session_id
                )
                self._finished_info = {"session_id": session_id, "topic": res.get("topic", seed_keyword)}
            except Exception as e:
                print(f"\n[!] LỖI THỰC THI DEEP PIPELINE: {e}\n")
                self._finished_info = {"session_id": session_id, "topic": seed_keyword}
            finally:
                sys.stdout = old_out
                self._is_pipeline_running = False

        threading.Thread(target=worker, daemon=True).start()
        return True

def main():
    import argparse
    parser = argparse.ArgumentParser(description="Scraping Tool Keyword - Desktop and Web LAN")
    parser.add_argument("--web", action="store_true", help="Chay che do Web Server chia se LAN")
    parser.add_argument("--port", type=int, default=8080, help="Cong port (mac dinh 8080)")
    args, _ = parser.parse_known_args()

    init_db()

    if args.web or "--web" in sys.argv:
        from web_server import run_server
        run_server(host="0.0.0.0", port=args.port)
        return

    api = WebviewAPI()

    window = webview.create_window(
        title="Scraping Tool Keyword - Pro (Antigravity IDE AI & SQLite)",
        html=APP_HTML,
        width=1240,
        height=830,
        min_size=(980, 660),
        resizable=True,
        js_api=api
    )
    api._window = window

    webview.start()

if __name__ == "__main__":
    main()
