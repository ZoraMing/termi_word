"""词书切换、列字段映射与可见性配置二级页面"""
from __future__ import annotations

import asyncio
import csv
import json
from pathlib import Path

from rich.markup import escape
from textual.app import ComposeResult
from textual.events import Key
from textual.screen import Screen
from textual.widgets import Static

IMPORTS_DIR = None

from termi_word.database.repositories import AppRepository
from termi_word.domain.results import ImportResult
from termi_word.services.import_service import ImportRow, ImportService
from termi_word.services.field_visibility_service import VISIBLE_FIELDS, load_visible_fields, save_visible_fields
from termi_word.ui import (
    field_row,
    is_footer_visible,
    render_content_block,
    render_footer,
    rule,
    safe_register_worker,
    safe_unregister_worker,
    toggle_footer_visible,
)
from termi_word.ui.layout import compute_frame_layout
from termi_word.ui.messages import format_import_result

CSV_FIELDS = ["w", "zh", "en", "us", "c", "core", "ex", "exz"]
FIELD_LABELS = {
    "w": "单词映射(w)",
    "zh": "中文映射(zh)",
    "en": "英文映射(en)",
    "us": "音标映射(us)",
    "c": "分类映射(c)",
    "core": "核心映射(core)",
    "ex": "例句映射(ex)",
    "exz": "翻译映射(exz)",
}
FIELD_DISPLAY_LABELS = {
    "zh": "中文释义",
    "en": "英文释义",
    "us": "音标",
    "c": "分类",
    "core": "核心释义",
    "ex": "例句",
    "exz": "例句翻译",
}


class DeckConfigScreen(Screen):
    """词书管理与列名绑定二级页面"""

    can_focus = True

    BINDINGS = [
        ("escape", "back", "返回"),
        ("up", "prev_field", "上"),
        ("down", "next_field", "下"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.selected = 0
        self.editing = False
        self.last_msg = ""
        self.last_msg_severity = "info"
        self.csv_files: list[str] = []
        self.csv_headers: list[str] = []
        self.csv_samples: dict[str, str] = {}
        self.active_deck_name = "无"
        self.mapping: dict[str, str] = {}
        self.is_busy = False
        self._save_worker = None
        self._import_worker = None
        self._is_importing = False
        self.visible_fields: set[str] = set()

        # 页面列表的行定义：(动作类型, 标签, 值)
        self.items: list[tuple[str, str, str]] = []

        # 列名选择状态
        self._editor_field: str | None = None
        self._editor_label = ""
        self._editor_options: list[tuple[str, str]] = []
        self._editor_index = 0

    def compose(self) -> ComposeResult:
        with Static(classes="frame-container"):
            yield Static(id="content-area")
            yield Static(id="message-area")
            yield Static(id="footer-area")

    def on_mount(self) -> None:
        self._footer_visible = True
        self.scan_csv_files()
        self.load_config()
        self.render_panel()
        self.focus()

    def on_key(self, event: Key) -> None:
        # 无条件放行全局搜索快捷键
        if self.app.is_search_shortcut(event.key):
            event.stop()
            self.app.open_search()
            return

        key = event.key

        # 如果当前正在选择 CSV 列
        if self.editing:
            if key == "escape":
                event.stop()
                self._close_editor()
                self.last_msg = "已取消选择。"
                self.last_msg_severity = "muted"
                self.render_panel()
            elif key in ("up", "k"):
                event.stop()
                self.action_prev_editor()
            elif key in ("down", "j"):
                event.stop()
                self.action_next_editor()
            elif key == "enter":
                event.stop()
                self._commit_editor()
            return

        if self.is_busy:
            event.stop()
            return

        # 普通浏览模式快捷键
        if key == "escape":
            event.stop()
            self.action_back()
            return

        if key in ("question_mark", "?"):
            event.stop()
            toggle_footer_visible(self)
            self.render_panel()
            return

        if key in ("up", "k"):
            event.stop()
            self.action_prev_field()
            return

        if key in ("down", "j"):
            event.stop()
            self.action_next_field()
            return

        if key == "space":
            event.stop()
            self.action_select()
            return

        if key == "enter":
            event.stop()
            self.action_select()
            return

    def scan_csv_files(self) -> None:
        """扫描外部导入目录下的所有 CSV 文件。"""
        path = IMPORTS_DIR
        if path is None:
            from termi_word.config import IMPORTS_DIR as cfg_imports_dir
            path = cfg_imports_dir
        self.csv_files = [
            p.name
            for p in sorted(path.glob("*.csv"))
            if not p.name.startswith(".")
        ]

    def load_config(self) -> None:
        """加载数据库配置与当前 CSV Headers"""
        from termi_word.config import IMPORTS_DIR
        with self.app.session_factory() as session:
            repo = AppRepository(session)
            setting = repo.get_settings()
            deck = repo.active_deck()

            if deck:
                self.active_deck_name = f"{deck.name}.csv"
            elif self.csv_files:
                self.active_deck_name = self.csv_files[0]
                db_deck = repo.get_or_create_deck(Path(self.active_deck_name).stem)
                setting.active_deck_id = db_deck.id
                session.commit()
            else:
                self.active_deck_name = "无可用CSV"

            deck_stem = Path(self.active_deck_name).stem
            import_service = ImportService(self.app.session_factory, csv_path=IMPORTS_DIR / self.active_deck_name)
            source_path = import_service.source_path(deck_stem)
            self.csv_headers = []
            self.csv_samples = {}
            if source_path.exists():
                try:
                    with source_path.open("r", encoding="utf-8-sig", newline="") as file:
                        reader = csv.DictReader(file)
                        self.csv_headers = reader.fieldnames or []
                        self.csv_samples = next(reader, None) or {}
                except (OSError, csv.Error):
                    self.csv_headers = []

            # 加载按词书划分的专属映射关系
            self.mapping = {}
            if setting.csv_column_mapping:
                try:
                    loaded = json.loads(setting.csv_column_mapping)
                    deck_stem = Path(self.active_deck_name).stem
                    if isinstance(loaded, dict):
                        if deck_stem in loaded and isinstance(loaded[deck_stem], dict):
                            self.mapping = loaded[deck_stem]
                        elif any(k in CSV_FIELDS for k in loaded):
                            self.mapping = loaded
                except Exception:
                    pass
            for f in CSV_FIELDS:
                if f not in self.mapping:
                    self.mapping[f] = f

            self.visible_fields = load_visible_fields(setting, Path(self.active_deck_name).stem)

        self.rebuild_items()

    def rebuild_items(self) -> None:
        """重构显示行列表"""
        self.items = [
            ("status", "当前使用", self.active_deck_name),
        ]

        for csv_file in self.csv_files:
            marker = "已启用" if csv_file == self.active_deck_name else "按 Enter 启用"
            self.items.append((f"deck:{csv_file}", csv_file, marker))

        self.items.append(("execute_import", "同步当前词书", "按 Enter 导入/更新数据库"))

        for f in CSV_FIELDS:
            self.items.append((f"map_{f}", FIELD_LABELS[f], self.mapping.get(f) or "(未绑定)"))

        for field in VISIBLE_FIELDS:
            self.items.append((f"visible_{field}", f"显示{FIELD_DISPLAY_LABELS[field]}", "是" if field in self.visible_fields else "否"))
        self.selected = min(self.selected, max(0, len(self.items) - 1))

    def apply_dynamic_layout(self, footer_text: str = "") -> tuple[int, int]:
        setting = getattr(self.app, "settings", None)
        if setting is None:
            with self.app.session_factory() as session:
                setting = AppRepository(session).get_settings()

        layout = compute_frame_layout(
            terminal_width=self.size.width,
            terminal_height=self.size.height,
            panel_min_height=setting.panel_min_height,
            panel_max_height=setting.panel_max_height,
            panel_max_width=setting.panel_max_width,
            footer_text=footer_text,
            message_rows=1,
            footer_visible=is_footer_visible(self),
        )

        container = self.query_one(".frame-container", Static)
        container.styles.height = layout.frame_height
        container.styles.min_height = layout.frame_height
        container.styles.max_height = layout.frame_height
        container.styles.width = layout.frame_width

        self.query_one("#footer-area", Static).styles.height = layout.footer_rows

        content = self.query_one("#content-area", Static)
        content.styles.height = layout.content_height
        content.styles.min_height = layout.content_height
        content.styles.max_height = layout.content_height

        return layout.content_height, layout.content_width

    def on_resize(self) -> None:
        self.render_panel()

    def render_panel(self) -> None:
        """根据当前配置渲染面板"""
        if self.editing:
            self._render_editor()
            return

        footer_text = "↑↓ 选择   Space 选中修改   Enter 确认/同步   Esc 返回"
        content_height, width = self.apply_dynamic_layout(footer_text)
        content_widget = self.query_one("#content-area", Static)
        msg_widget = self.query_one("#message-area", Static)
        footer_widget = self.query_one("#footer-area", Static)

        title = "词书配置 / 浏览"
        eff_height = max(1, content_height - 2)

        start_idx = 0
        if self.selected >= eff_height:
            start_idx = self.selected - eff_height + 1

        body_lines = []
        for index in range(start_idx, min(len(self.items), start_idx + eff_height)):
            key, label, val_str = self.items[index]
            is_sel = index == self.selected
            if key.startswith("deck:") and label == self.active_deck_name:
                label = f"* {label}"
            body_lines.append(field_row(label, val_str, selected=is_sel, width=16))

        while len(body_lines) < eff_height:
            body_lines.append("")

        lines = [title, rule(width=width)] + body_lines
        content_widget.update(render_content_block(lines, height=content_height, width=width))

        msg_widget.remove_class("success", "error", "muted")
        if self.last_msg_severity != "info":
            msg_widget.add_class(self.last_msg_severity)

        msg_widget.update(self.last_msg or f"当前使用：{self.active_deck_name}")
        footer_output = render_footer(footer_text, width) if is_footer_visible(self) else ""
        footer_widget.update(footer_output)

    def _render_editor(self) -> None:
        """在内容区直接展开候选 CSV 列，避免弹出层遮挡页面。"""
        footer_text = "↑↓ 选择   Enter 确认   Esc 取消"
        content_height, width = self.apply_dynamic_layout(footer_text)
        content_widget = self.query_one("#content-area", Static)
        msg_widget = self.query_one("#message-area", Static)
        footer_widget = self.query_one("#footer-area", Static)

        eff_height = max(1, content_height - 2)
        start_idx = max(0, self._editor_index - eff_height + 1)

        body_lines = []
        for index in range(start_idx, min(len(self._editor_options), start_idx + eff_height)):
            _value, option_label = self._editor_options[index]
            prefix = "> " if index == self._editor_index else "  "
            body_lines.append(f"{prefix}{option_label}")

        while len(body_lines) < eff_height:
            body_lines.append("")

        lines = ["词书配置 / 选择列", rule(width=width)] + body_lines
        content_widget.update(render_content_block(lines, height=content_height, width=width))

        msg_widget.remove_class("success", "error", "muted")
        if self.last_msg_severity != "info":
            msg_widget.add_class(self.last_msg_severity)

        msg_widget.update(self.last_msg or f"正在选择【{self._editor_label}】对应的 CSV 列。")
        footer_output = render_footer(footer_text, width) if is_footer_visible(self) else ""
        footer_widget.update(footer_output)

    def action_prev_editor(self) -> None:
        self._editor_index = max(0, self._editor_index - 1)
        self.render_panel()

    def action_next_editor(self) -> None:
        self._editor_index = min(len(self._editor_options) - 1, self._editor_index + 1)
        self.render_panel()

    def action_prev_field(self) -> None:
        self.selected = max(0, self.selected - 1)
        self.render_panel()

    def action_next_field(self) -> None:
        self.selected = min(len(self.items) - 1, self.selected + 1)
        self.render_panel()

    def action_back(self) -> None:
        if self.editing:
            self._close_editor()
            return
        self._cancel_workers()
        self.app.pop_screen()

    def on_unmount(self) -> None:
        self._cancel_workers()

    def action_select(self) -> None:
        """用户确认或修改某项"""
        key, label, val_str = self.items[self.selected]

        if key == "status":
            self.last_msg = f"当前正在使用：{self.active_deck_name}"
            self.last_msg_severity = "info"
            self.render_panel()
            return

        # 1. 切换选择词书
        if key.startswith("deck:"):
            deck_name = key.split(":", 1)[1]
            if deck_name == self.active_deck_name:
                self.last_msg = "该词书已处于启用状态"
                self.last_msg_severity = "info"
                self.render_panel()
                return
            self.active_deck_name = deck_name
            self._do_sync_deck()
            return

        # 2. 映射关系：从当前 CSV 表头选择列
        if key.startswith("map_"):
            field_name = key[4:]
            self._open_editor(field_name, label)
            return

        # 3. 字段可见性控制
        if key.startswith("visible_"):
            self._do_save_visibility(key, label)
            return

        # 4. 执行数据同步导入
        if key == "execute_import":
            self.last_msg = "正在同步词包数据中..."
            self.render_panel()
            self.start_csv_import()
            return

    def _open_editor(self, field_name: str, label: str) -> None:
        """在内容区展开当前词书 CSV 的候选列。"""
        if not self.csv_headers:
            self.last_msg = "当前词书 CSV 不存在或没有表头，无法编辑映射。"
            self.last_msg_severity = "error"
            self.render_panel()
            return

        options: list[tuple[str, str]] = []
        if field_name != "w":
            options.append(("", "(未绑定)"))
        for header in self.csv_headers:
            sample = " ".join(self.csv_samples.get(header, "").split())
            option_label = f"{header}（{sample}）" if sample else header
            options.append((header, escape(option_label)))

        current_val = self.mapping.get(field_name) or ""
        self._editor_field = field_name
        self._editor_label = label
        self._editor_options = options
        self._editor_index = next(
            (index for index, (value, _) in enumerate(options) if value == current_val),
            0,
        )
        self.editing = True
        self.last_msg = f"正在选择【{label}】对应的 CSV 列。"
        self.last_msg_severity = "info"
        self.render_panel()

    def _commit_editor(self) -> None:
        """提交当前高亮的 CSV 列并保存映射。"""
        if self._editor_field is None or not self._editor_options:
            self._close_editor()
            return

        field_name = self._editor_field
        label = self._editor_label
        old_val = self.mapping.get(field_name)
        new_val = self._editor_options[self._editor_index][0]
        self.editing = False
        self._editor_field = None
        self._editor_options = []

        if old_val == new_val:
            self.last_msg = f"【{label}】映射保持不变。"
            self.last_msg_severity = "muted"
            self.render_panel()
            return

        self.mapping[field_name] = new_val
        self._do_save_mapping(field_name, label, old_val)

    def _close_editor(self) -> None:
        """关闭列名选择并恢复浏览模式。"""
        self.editing = False
        self._editor_field = None
        self._editor_options = []
        self.render_panel()

    def _do_save_mapping(self, field_name: str, label: str, old_val: str | None) -> None:
        """保存更新后的映射至 SQLite 数据库"""
        self.is_busy = True
        self.last_msg = "正在保存映射配置..."
        self.last_msg_severity = "info"
        self.render_panel()
        self._save_worker = self.run_worker(self._async_save_mapping(field_name, label, old_val), exclusive=True)
        safe_register_worker(self, self._save_worker)

    async def _async_save_mapping(self, field_name: str, label: str, old_val: str | None) -> None:
        try:
            await asyncio.to_thread(self._save_mapping_db)
            self.rebuild_items()
            val_display = self.mapping.get(field_name) or "(未绑定)"
            self.last_msg = f"已将【{label}】映射设置为 CSV 列: {val_display}"
            self.last_msg_severity = "success"
        except Exception as exc:
            self.mapping[field_name] = old_val or ""
            self.last_msg = f"保存映射失败: {exc}"
            self.last_msg_severity = "error"
        finally:
            self.is_busy = False
            safe_unregister_worker(self, self._save_worker)
            self._save_worker = None
            if getattr(self, "is_mounted", True):
                self.render_panel()

    def start_csv_import(self) -> None:
        """启动词书同步 worker"""
        if self._is_importing:
            self.last_msg = "词书同步正在进行中，请稍候。"
            self.last_msg_severity = "info"
            self.render_panel()
            return
        self._is_importing = True
        self._import_worker = self.run_worker(self.run_csv_import(), exclusive=True)
        safe_register_worker(self, self._import_worker)

    def _do_sync_deck(self) -> None:
        """异步切换词书配置并同步数据"""
        self.is_busy = True
        self.last_msg = "正在切换词包并解析配置..."
        self.last_msg_severity = "info"
        self.render_panel()
        self._save_worker = self.run_worker(self._async_sync_deck(), exclusive=True)
        safe_register_worker(self, self._save_worker)

    async def _async_sync_deck(self) -> None:
        try:
            deck_stem = Path(self.active_deck_name).stem
            await asyncio.to_thread(self._save_deck_selection_db, deck_stem)
            await asyncio.to_thread(self.load_config)
            self.last_msg = "正在同步词包数据中..."
            self.render_panel()
            self.start_csv_import()
        except Exception as exc:
            self.last_msg = f"切换词包发生错误: {exc}"
            self.last_msg_severity = "error"
        finally:
            self.is_busy = False
            safe_unregister_worker(self, self._save_worker)
            self._save_worker = None
            if getattr(self, "is_mounted", True):
                self.render_panel()

    def _save_deck_selection_db(self, deck_stem: str) -> None:
        """保存当前所选词书配置"""
        with self.app.session_factory() as session:
            repo = AppRepository(session)
            setting = repo.get_settings()
            db_deck = repo.get_or_create_deck(deck_stem)
            setting.active_deck_id = db_deck.id
            session.commit()

    def _save_mapping_db(self) -> None:
        """保存绑定关系到数据库（按词书独立隔离）"""
        deck_stem = Path(self.active_deck_name).stem
        with self.app.session_factory() as session:
            repo = AppRepository(session)
            setting = repo.get_settings()
            all_mappings = {}
            if setting.csv_column_mapping:
                try:
                    loaded = json.loads(setting.csv_column_mapping)
                    if isinstance(loaded, dict):
                        if any(k in CSV_FIELDS for k in loaded):
                            all_mappings[deck_stem] = loaded
                        else:
                            all_mappings = loaded
                except Exception:
                    pass
            all_mappings[deck_stem] = self.mapping
            setting.csv_column_mapping = json.dumps(all_mappings, ensure_ascii=False)
            session.commit()

    def _do_save_visibility(self, key: str, label: str) -> None:
        """异步保存字段展示状态"""
        self.is_busy = True
        self.last_msg = "正在更新字段展示..."
        self.last_msg_severity = "info"
        self.render_panel()
        self._save_worker = self.run_worker(self._async_save_visibility(key, label), exclusive=True)
        safe_register_worker(self, self._save_worker)

    async def _async_save_visibility(self, key: str, label: str) -> None:
        field_name = key.removeprefix("visible_")
        old_fields = set(self.visible_fields)
        if field_name in self.visible_fields:
            self.visible_fields.remove(field_name)
        else:
            self.visible_fields.add(field_name)

        try:
            await asyncio.to_thread(self._save_visibility_db)
            self.rebuild_items()
            self.last_msg = f"已更新【{label}】展示状态。"
            self.last_msg_severity = "success"
        except Exception as exc:
            self.visible_fields = old_fields
            self.last_msg = f"保存展示更新失败: {exc}"
            self.last_msg_severity = "error"
        finally:
            self.is_busy = False
            safe_unregister_worker(self, self._save_worker)
            self._save_worker = None
            if getattr(self, "is_mounted", True):
                self.render_panel()

    def _save_visibility_db(self) -> None:
        with self.app.session_factory() as session:
            repo = AppRepository(session)
            setting = repo.get_settings()
            deck_stem = Path(self.active_deck_name).stem
            save_visible_fields(setting, deck_stem, self.visible_fields)
            session.commit()

    def _cancel_workers(self) -> None:
        """非阻塞式取消后台 Worker，防止页面关闭死锁卡顿"""
        for attr in ("_import_worker", "_save_worker"):
            worker = getattr(self, attr, None)
            if worker is not None:
                try:
                    worker.cancel()
                except Exception:
                    pass
                setattr(self, attr, None)
        self._is_importing = False
        self.is_busy = False

    async def run_csv_import(self) -> None:
        """执行 CSV 导入至 SQLite 数据库"""
        path = IMPORTS_DIR
        if path is None:
            from termi_word.config import IMPORTS_DIR as cfg_imports_dir
            path = cfg_imports_dir
        deck_stem = Path(self.active_deck_name).stem
        import_service = ImportService(self.app.session_factory, csv_path=path / self.active_deck_name)

        try:
            csv_to_use, rows, missing = await asyncio.to_thread(import_service.read_source_rows, deck_stem)
            if not csv_to_use.exists():
                result = ImportResult(source_missing=str(csv_to_use))
            elif missing:
                result = ImportResult(missing_fields=missing)
            else:
                result = await self._import_rows_in_batches(import_service, deck_stem, rows)
            res_msg = format_import_result(result)
            if result.missing_fields:
                self.last_msg = res_msg
                self.last_msg_severity = "error"
            elif result.source_missing:
                self.last_msg = res_msg
                self.last_msg_severity = "error"
            elif result.imported == 0 and result.updated == 0:
                self.last_msg = f"未检测到内容变化：{res_msg}"
                self.last_msg_severity = "muted"
            else:
                self.last_msg = f"同步成功！{res_msg}"
                self.last_msg_severity = "success"
        except Exception as e:
            self.last_msg = f"同步失败（系统异常）: {e}"
            self.last_msg_severity = "error"
        finally:
            self._is_importing = False
            safe_unregister_worker(self, self._import_worker)
            self._import_worker = None
        if getattr(self, "is_mounted", True):
            self.render_panel()

    async def _import_rows_in_batches(
        self,
        import_service: ImportService,
        deck_stem: str,
        rows: list[ImportRow],
    ) -> ImportResult:
        imported = 0
        updated = 0
        skipped = 0
        batch_size = import_service.BATCH_SIZE

        for start in range(0, len(rows), batch_size):
            await asyncio.sleep(0)
            batch = rows[start:start + batch_size]
            partial = await asyncio.to_thread(
                import_service.import_prepared_rows,
                deck_stem,
                batch,
                set(),
            )
            imported += partial.imported
            updated += partial.updated
            skipped += partial.skipped

        return ImportResult(imported=imported, updated=updated, skipped=skipped)
