# -*- coding: utf-8 -*-
"""
app_gui.py - Графическое приложение на PySide6 для просмотра книги,
компиляции в PDF и интерактивного взаимодействия с локальной нейросетью.
"""

import os
import sys
import re
import html
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt, QThread, Signal, Slot
from PySide6.QtGui import QPixmap, QImage, QFont, QKeySequence, QShortcut, QIcon
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QSplitter, QPushButton, QLabel, QComboBox, QLineEdit, QTextBrowser,
    QPlainTextEdit, QProgressBar, QSpinBox, QScrollArea, QTabWidget,
    QMessageBox, QFrame, QSizePolicy, QFileDialog
)

from pdf_engine import compile_markdown_to_pdf, render_pdf_page_image
from editor_engine import BookEditorEngine
from local_llm import LocalLLMClient, SYSTEM_PROMPT


class CompileWorker(QThread):
    progress = Signal(int)
    done = Signal(bool, str, int)

    def __init__(self, md_path, pdf_path):
        super().__init__()
        self.md_path = md_path
        self.pdf_path = pdf_path

    def run(self):
        try:
            success, msg, pages = compile_markdown_to_pdf(
                self.md_path, self.pdf_path, on_progress=self.progress.emit
            )
            self.done.emit(success, msg, pages)
        except Exception as e:
            self.done.emit(False, str(e), 0)


class ChatWorker(QThread):
    chunk = Signal(str)
    done = Signal(str, bool, str)

    def __init__(self, client, model_name, messages):
        super().__init__()
        self.client = client
        self.model_name = model_name
        self.messages = messages

    def run(self):
        try:
            full_reply = self.client.stream_chat(
                self.model_name, self.messages, on_chunk=self.chunk.emit
            )
            self.done.emit(full_reply, True, "")
        except Exception as e:
            self.done.emit("", False, str(e))


class MainWindow(QMainWindow):
    def __init__(self, md_path, pdf_path):
        super().__init__()
        self.md_path = os.path.abspath(md_path)
        self.pdf_path = os.path.abspath(pdf_path)

        self.editor = BookEditorEngine(self.md_path)
        self.llm_client = LocalLLMClient()
        self.chat_history = [
            {"role": "system", "content": SYSTEM_PROMPT}
        ]

        self.current_page = 1
        self.total_pages = 1
        self.zoom_factor = 1.0
        self.active_worker = None
        self.pending_patches = []

        self.setWindowTitle("Редактор книги и компилятор PDF с локальной нейросетью — Ousterhout Software Design")
        self.resize(1380, 880)

        self.setup_ui()
        self.check_llm_status()
        self.load_pdf_view()

    def setup_ui(self):
        main_widget = QWidget()
        self.setCentralWidget(main_widget)
        main_layout = QHBoxLayout(main_widget)
        main_layout.setContentsMargins(8, 8, 8, 8)

        splitter = QSplitter(Qt.Horizontal)
        main_layout.addWidget(splitter)

        # ==========================================
        # Левая панель: Просмотр PDF / Редактор Markdown
        # ==========================================
        left_container = QWidget()
        left_layout = QVBoxLayout(left_container)
        left_layout.setContentsMargins(0, 0, 0, 0)

        # Вкладки: PDF и Markdown
        self.tabs = QTabWidget()
        
        # 1. Вкладка PDF
        pdf_tab = QWidget()
        pdf_layout = QVBoxLayout(pdf_tab)
        pdf_layout.setContentsMargins(4, 4, 4, 4)

        # Панель навигации по PDF
        nav_bar = QHBoxLayout()
        self.btn_prev = QPushButton("◀ Назад")
        self.btn_prev.clicked.connect(self.prev_page)
        nav_bar.addWidget(self.btn_prev)

        self.page_spin = QSpinBox()
        self.page_spin.setMinimum(1)
        self.page_spin.setMaximum(1)
        self.page_spin.valueChanged.connect(self.on_page_spin_changed)
        nav_bar.addWidget(self.page_spin)

        self.lbl_page_count = QLabel("из 1")
        nav_bar.addWidget(self.lbl_page_count)

        self.btn_next = QPushButton("Вперёд ▶")
        self.btn_next.clicked.connect(self.next_page)
        nav_bar.addWidget(self.btn_next)

        nav_bar.addSpacing(15)

        self.btn_zoom_out = QPushButton("🔍 -")
        self.btn_zoom_out.clicked.connect(self.zoom_out)
        nav_bar.addWidget(self.btn_zoom_out)

        self.lbl_zoom = QLabel("100%")
        nav_bar.addWidget(self.lbl_zoom)

        self.btn_zoom_in = QPushButton("🔍 +")
        self.btn_zoom_in.clicked.connect(self.zoom_in)
        nav_bar.addWidget(self.btn_zoom_in)

        self.btn_fit_width = QPushButton("По ширине")
        self.btn_fit_width.clicked.connect(self.zoom_fit_width)
        nav_bar.addWidget(self.btn_fit_width)

        nav_bar.addStretch()
        pdf_layout.addLayout(nav_bar)

        # Область отображения страницы
        self.pdf_scroll = QScrollArea()
        self.pdf_scroll.setAlignment(Qt.AlignCenter)
        self.pdf_scroll.setStyleSheet("background-color: #525659;")
        self.lbl_page_image = QLabel()
        self.lbl_page_image.setAlignment(Qt.AlignCenter)
        self.pdf_scroll.setWidget(self.lbl_page_image)
        self.pdf_scroll.setWidgetResizable(True)
        pdf_layout.addWidget(self.pdf_scroll)

        self.tabs.addTab(pdf_tab, "📖 Просмотр PDF")

        # 2. Вкладка исходного текста Markdown
        md_tab = QWidget()
        md_layout = QVBoxLayout(md_tab)
        md_layout.setContentsMargins(4, 4, 4, 4)

        md_toolbar = QHBoxLayout()
        self.btn_open_md = QPushButton("📂 Открыть файл...")
        self.btn_open_md.clicked.connect(self.choose_file_dialog)
        md_toolbar.addWidget(self.btn_open_md)

        self.btn_save_md = QPushButton("💾 Сохранить")
        self.btn_save_md.clicked.connect(self.save_manual_markdown)
        md_toolbar.addWidget(self.btn_save_md)

        self.btn_undo_md = QPushButton("↩ Откат")
        self.btn_undo_md.clicked.connect(self.undo_action)
        md_toolbar.addWidget(self.btn_undo_md)

        self.btn_redo_md = QPushButton("↪ Повтор")
        self.btn_redo_md.clicked.connect(self.redo_action)
        md_toolbar.addWidget(self.btn_redo_md)

        self.lbl_active_filename = QLabel(f"<b>Файл:</b> {os.path.basename(self.md_path)}")
        self.lbl_active_filename.setStyleSheet("color: #2980b9; margin-left: 8px;")
        md_toolbar.addWidget(self.lbl_active_filename)

        md_toolbar.addStretch()
        md_layout.addLayout(md_toolbar)

        self.txt_markdown = QPlainTextEdit()
        font_mono = QFont("Consolas", 10)
        self.txt_markdown.setFont(font_mono)
        md_layout.addWidget(self.txt_markdown)

        self.tabs.addTab(md_tab, "📝 Исходный Markdown")
        self.tabs.currentChanged.connect(self.on_tab_changed)

        left_layout.addWidget(self.tabs)

        # ==========================================
        # Правая панель: Чат с локальной нейросетью
        # ==========================================
        right_container = QWidget()
        right_layout = QVBoxLayout(right_container)
        right_layout.setContentsMargins(6, 4, 4, 4)

        # 1. Статус локальной нейросети и выбор модели
        server_box = QFrame()
        server_box.setFrameShape(QFrame.StyledPanel)
        server_layout = QVBoxLayout(server_box)
        server_layout.setContentsMargins(6, 6, 6, 6)

        line1 = QHBoxLayout()
        self.lbl_status_icon = QLabel("🔴")
        line1.addWidget(self.lbl_status_icon)
        self.lbl_status_text = QLabel("Проверка Ollama / LM Studio...")
        line1.addWidget(self.lbl_status_text)
        line1.addStretch()
        self.btn_refresh_status = QPushButton("🔄 Проверить")
        self.btn_refresh_status.clicked.connect(self.check_llm_status)
        line1.addWidget(self.btn_refresh_status)
        server_layout.addLayout(line1)

        line2 = QHBoxLayout()
        line2.addWidget(QLabel("Модель:"))
        self.combo_model = QComboBox()
        self.combo_model.setEditable(True)
        self.combo_model.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        line2.addWidget(self.combo_model)
        server_layout.addLayout(line2)

        right_layout.addWidget(server_box)

        # 2. История диалога
        self.chat_browser = QTextBrowser()
        self.chat_browser.setOpenExternalLinks(True)
        self.chat_browser.setStyleSheet("""
            QTextBrowser {
                background-color: #ffffff;
                border: 1px solid #dcdcdc;
                border-radius: 6px;
                padding: 8px;
                font-family: Arial, sans-serif;
                font-size: 13px;
            }
        """)
        right_layout.addWidget(self.chat_browser)

        # Панель подтверждения замены в тексте
        self.confirm_frame = QFrame()
        self.confirm_frame.setStyleSheet("""
            QFrame {
                background-color: #fff9db;
                border: 2px solid #f59f00;
                border-radius: 6px;
                padding: 6px 10px;
            }
        """)
        confirm_layout = QVBoxLayout(self.confirm_frame)
        self.lbl_confirm_text = QLabel("⚠️ <b>Нейросеть предлагает замену в тексте книги. Подтвердить?</b>")
        self.lbl_confirm_text.setStyleSheet("color: #d9480f; font-size: 12px;")
        confirm_layout.addWidget(self.lbl_confirm_text)

        confirm_btn_row = QHBoxLayout()
        self.btn_confirm_action = QPushButton("✅ Подтвердить и заменить в тексте")
        self.btn_confirm_action.setStyleSheet("background-color: #2b8a3e; color: white; font-weight: bold; padding: 6px 12px; border-radius: 4px;")
        self.btn_confirm_action.clicked.connect(self.confirm_pending_patches)
        confirm_btn_row.addWidget(self.btn_confirm_action)

        self.btn_reject_action = QPushButton("❌ Отклонить")
        self.btn_reject_action.setStyleSheet("background-color: #868e96; color: white; padding: 6px 12px; border-radius: 4px;")
        self.btn_reject_action.clicked.connect(self.reject_pending_patches)
        confirm_btn_row.addWidget(self.btn_reject_action)
        confirm_layout.addLayout(confirm_btn_row)

        self.confirm_frame.setVisible(False)
        right_layout.addWidget(self.confirm_frame)

        # 3. Быстрые действия
        quick_bar = QHBoxLayout()
        self.btn_rebuild_pdf = QPushButton("⚡ Перекомпилировать PDF")
        self.btn_rebuild_pdf.setStyleSheet("font-weight: bold; background-color: #1b365d; color: white; padding: 6px;")
        self.btn_rebuild_pdf.clicked.connect(self.recompile_pdf)
        quick_bar.addWidget(self.btn_rebuild_pdf)

        self.btn_add_pagebreak = QPushButton("📑 Вставить разрыв")
        self.btn_add_pagebreak.clicked.connect(self.insert_pagebreak_prompt)
        quick_bar.addWidget(self.btn_add_pagebreak)
        right_layout.addLayout(quick_bar)

        # 4. Прогресс-бар сборки
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        right_layout.addWidget(self.progress_bar)

        # 5. Поле ввода промпта
        self.txt_prompt = QPlainTextEdit()
        self.txt_prompt.setPlaceholderText("Напишите запрос нейросети (например: «Перепиши пример со связным списком в главе 4 на Python», «Вставь разрыв перед разделом 10.3»)...")
        self.txt_prompt.setMaximumHeight(85)
        self.txt_prompt.setFont(QFont("Arial", 10))
        right_layout.addWidget(self.txt_prompt)

        btn_row = QHBoxLayout()
        self.lbl_shortcut = QLabel("Отправка: <b>Ctrl+Enter</b>")
        self.lbl_shortcut.setStyleSheet("color: #777;")
        btn_row.addWidget(self.lbl_shortcut)
        btn_row.addStretch()

        self.btn_send = QPushButton("Отправить запрос ✈")
        self.btn_send.setStyleSheet("background-color: #27ae60; color: white; font-weight: bold; padding: 6px 14px;")
        self.btn_send.clicked.connect(self.send_chat_message)
        btn_row.addWidget(self.btn_send)

        self.btn_stop = QPushButton("⏹ Стоп")
        self.btn_stop.setStyleSheet("background-color: #e74c3c; color: white; font-weight: bold; padding: 6px 14px;")
        self.btn_stop.clicked.connect(self.stop_chat_worker)
        self.btn_stop.setVisible(False)
        btn_row.addWidget(self.btn_stop)
        right_layout.addLayout(btn_row)

        splitter.addWidget(left_container)
        splitter.addWidget(right_container)
        splitter.setSizes([840, 540])

        # Горячие клавиши
        QShortcut(QKeySequence("Ctrl+Return"), self, self.send_chat_message)
        QShortcut(QKeySequence("Ctrl+Enter"), self, self.send_chat_message)
        QShortcut(QKeySequence("Left"), self, self.prev_page)
        QShortcut(QKeySequence("Right"), self, self.next_page)

        # Приветственное сообщение
        self.append_chat_bubble(
            "Ассистент",
            "Здравствуйте! Я подключен к вашей книге «Философия проектирования ПО». "
            "Вы можете просить меня изменить формулировки, адаптировать примеры кода, проверить соответствие глоссарию "
            "или оптимизировать разбивку на страницы. Нажмите <b>«⚡ Перекомпилировать PDF»</b> для обновления документа!"
        )

    # ==========================================
    # Логика работы с PDF
    # ==========================================
    def load_pdf_view(self):
        if not os.path.exists(self.pdf_path):
            self.lbl_page_image.setText("PDF-файл ещё не создан. Нажмите «⚡ Перекомпилировать PDF».")
            return

        import pymupdf
        try:
            doc = pymupdf.open(self.pdf_path)
            self.total_pages = len(doc)
            doc.close()
        except Exception:
            self.total_pages = 1

        self.page_spin.blockSignals(True)
        self.page_spin.setMaximum(max(1, self.total_pages))
        self.page_spin.setValue(self.current_page)
        self.page_spin.blockSignals(False)

        self.lbl_page_count.setText(f"из {self.total_pages}")
        self.render_current_page()

    def render_current_page(self):
        if not os.path.exists(self.pdf_path):
            return

        dpi = int(120 * self.zoom_factor)
        png_bytes, w, h = render_pdf_page_image(self.pdf_path, self.current_page, dpi=dpi)
        if png_bytes:
            q_img = QImage.fromData(png_bytes)
            pix = QPixmap.fromImage(q_img)
            self.lbl_page_image.setPixmap(pix)
            self.lbl_zoom.setText(f"{int(self.zoom_factor * 100)}%")

    def prev_page(self):
        if self.current_page > 1:
            self.current_page -= 1
            self.page_spin.setValue(self.current_page)
            self.render_current_page()

    def next_page(self):
        if self.current_page < self.total_pages:
            self.current_page += 1
            self.page_spin.setValue(self.current_page)
            self.render_current_page()

    def on_page_spin_changed(self, val):
        self.current_page = val
        self.render_current_page()

    def zoom_in(self):
        if self.zoom_factor < 2.5:
            self.zoom_factor += 0.2
            self.render_current_page()

    def zoom_out(self):
        if self.zoom_factor > 0.4:
            self.zoom_factor -= 0.2
            self.render_current_page()

    def zoom_fit_width(self):
        self.zoom_factor = 1.0
        self.render_current_page()

    # ==========================================
    # Логика вкладок и Markdown
    # ==========================================
    def on_tab_changed(self, index):
        if index == 1:
            # Загружаем свежий Markdown в редактор
            content = self.editor.load_content()
            self.txt_markdown.setPlainText(content)

    def choose_file_dialog(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Выберите файл для редактирования и конвертации",
            os.path.dirname(self.md_path),
            "Markdown и текстовые файлы (*.md *.markdown *.txt);;Все файлы (*.*)"
        )
        if file_path:
            self.md_path = os.path.abspath(file_path)
            self.editor.set_file(self.md_path)
            self.txt_markdown.setPlainText(self.editor.load_content())
            if hasattr(self, 'lbl_active_filename'):
                self.lbl_active_filename.setText(f"<b>Файл:</b> {os.path.basename(self.md_path)}")

            # Связанный PDF
            base, _ = os.path.splitext(self.md_path)
            cand_pdf = f"{base}.pdf"
            if os.path.exists(cand_pdf):
                self.pdf_path = cand_pdf
                self.load_pdf_view()

            self.append_chat_bubble("Система", f"📂 Активный файл переключен на: <b>{os.path.basename(self.md_path)}</b>. Запросы к нейросети и правки теперь применяются к нему.")

    def save_manual_markdown(self):
        new_text = self.txt_markdown.toPlainText()
        self.editor.save_content(new_text)
        QMessageBox.information(self, "Сохранено", "Файл Markdown успешно сохранён!")

    def undo_action(self):
        ok, msg = self.editor.undo()
        if ok:
            self.txt_markdown.setPlainText(self.editor.load_content())
            self.append_chat_bubble("Система", f"↩ {msg}")
        else:
            QMessageBox.information(self, "Отмена", msg)

    def redo_action(self):
        ok, msg = self.editor.redo()
        if ok:
            self.txt_markdown.setPlainText(self.editor.load_content())
            self.append_chat_bubble("Система", f"↪ {msg}")
        else:
            QMessageBox.information(self, "Повтор", msg)

    # ==========================================
    # Логика компиляции PDF
    # ==========================================
    def recompile_pdf(self):
        if self.active_worker and self.active_worker.isRunning():
            return

        base, _ = os.path.splitext(self.md_path)
        if os.path.basename(self.md_path) == "translated_programming_book.md":
            self.pdf_path = os.path.join(os.path.dirname(self.md_path), "2018-John Ousterhout-A Philosophy of Software Design (Russian).pdf")
        else:
            self.pdf_path = f"{base}.pdf"

        self.btn_rebuild_pdf.setEnabled(False)
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(True)

        self.worker = CompileWorker(self.md_path, self.pdf_path)
        self.worker.progress.connect(self.progress_bar.setValue)
        self.worker.done.connect(self.on_compile_done)
        self.worker.start()

    def on_compile_done(self, success, message, pages):
        self.btn_rebuild_pdf.setEnabled(True)
        self.progress_bar.setVisible(False)
        if success:
            self.load_pdf_view()
            self.append_chat_bubble("Система", f"✅ <b>Компиляция завершена:</b> {message}")
        else:
            QMessageBox.critical(self, "Ошибка компиляции", message)
            self.append_chat_bubble("Система", f"❌ <b>Ошибка:</b> {message}")

    # ==========================================
    # Логика чата с локальной нейросетью
    # ==========================================
    def check_llm_status(self):
        connected, text, models = self.llm_client.check_connection()
        if connected:
            self.lbl_status_icon.setText("🟢")
            self.lbl_status_text.setText(f"Подключено: {text}")
            self.combo_model.clear()
            for m in models:
                self.combo_model.addItem(m)
            if not models:
                # Если список пуст, предложим популярные имена
                self.combo_model.addItems(["qwen2.5:3b", "qwen2.5:7b", "llama3.2", "mistral"])
        else:
            self.lbl_status_icon.setText("🔴")
            self.lbl_status_text.setText("Локальный сервер не запущен (Ollama/LM Studio)")
            if self.combo_model.count() == 0:
                self.combo_model.addItems(["qwen2.5:3b", "qwen2.5:7b", "llama3.2"])

    def insert_pagebreak_prompt(self):
        self.txt_prompt.setPlainText(
            f"Вставь тег разрыва страницы <!-- PAGEBREAK --> перед началом следующего раздела на странице {self.current_page}."
        )

    def append_chat_bubble(self, sender, text_html):
        is_user = (sender == "Вы")
        bg_col = "#e3f2fd" if is_user else "#f5f5f5"
        border_col = "#90caf9" if is_user else "#e0e0e0"
        align = "right" if is_user else "left"

        formatted_html = f"""
        <div style="margin: 6px 0; text-align: {align};">
            <span style="font-size: 11px; color: #666;"><b>{sender}</b></span><br/>
            <div style="display: inline-block; background-color: {bg_col}; border: 1px solid {border_col};
                        border-radius: 8px; padding: 8px 12px; text-align: left; max-width: 90%;">
                {text_html}
            </div>
        </div>
        """
        self.chat_browser.append(formatted_html)
        self.chat_browser.moveCursor(QtGui.QTextCursor.End)

    def confirm_pending_patches(self):
        if not self.pending_patches:
            return
        applied = 0
        logs = []
        for s, r in self.pending_patches:
            ok, msg = self.editor.apply_single_patch(s, r)
            if ok:
                applied += 1
            logs.append(msg)

        self.pending_patches = []
        self.confirm_frame.setVisible(False)

        if applied > 0:
            # Обновляем текст во вкладке Markdown
            self.txt_markdown.setPlainText(self.editor.load_content())
            success_html = (
                f"<div style='background: #e8f5e9; border: 1px solid #2e7d32; color: #2e7d32; padding: 8px; border-radius: 6px; font-weight: bold;'>"
                f"✅ Замена подтверждена и успешно внесена в текст книги! (Применено: {applied})<br/>"
                f"<span style='font-size: 11px; font-weight: normal; color: #333;'>Текст в редакторе Markdown обновлен. Запускаю перекомпиляцию PDF...</span>"
                f"</div>"
            )
            self.append_chat_bubble("Ассистент", success_html)
            self.recompile_pdf()
        else:
            err_html = (
                f"<div style='background: #ffebee; border: 1px solid #c62828; color: #c62828; padding: 8px; border-radius: 6px; font-weight: bold;'>"
                f"❌ Не удалось применить замену:<br/>"
                f"<span style='font-size: 11px; font-weight: normal; color: #333;'>" + "<br/>".join(logs) + "</span>"
                f"</div>"
            )
            self.append_chat_bubble("Ассистент", err_html)

    def reject_pending_patches(self):
        self.pending_patches = []
        self.confirm_frame.setVisible(False)
        self.append_chat_bubble("Ассистент", "<div style='color: #666;'>❌ <b>Замена отклонена.</b> Текст книги оставлен без изменений.</div>")

    def send_chat_message(self):
        user_text = self.txt_prompt.toPlainText().strip()
        if not user_text:
            return

        # Проверяем подтверждение/отклонение ожидающей замены
        if self.pending_patches:
            is_affirmative = bool(re.match(r'^(да|подтверждаю|примени|применяй|замени|заменяй|ок|хорошо|согласен|давай|вноси|yes|y|\+)$', user_text.lower()))
            is_negative = bool(re.match(r'^(нет|отмена|не надо|не заменяй|отклонить|no|n|\-)$', user_text.lower()))

            if is_affirmative:
                self.txt_prompt.clear()
                self.append_chat_bubble("Вы", html.escape(user_text))
                self.confirm_pending_patches()
                return
            elif is_negative:
                self.txt_prompt.clear()
                self.append_chat_bubble("Вы", html.escape(user_text))
                self.reject_pending_patches()
                return

        model = self.combo_model.currentText().strip()
        if not model:
            QMessageBox.warning(self, "Внимание", "Укажите имя модели (например, qwen2.5:3b)")
            return

        self.txt_prompt.clear()
        self.append_chat_bubble("Вы", html.escape(user_text).replace('\n', '<br/>'))

        # Формируем контекст: добавим текущий заголовок / главу
        self.chat_history.append({"role": "user", "content": user_text})

        self.btn_send.setVisible(False)
        self.btn_stop.setVisible(True)
        self.chat_worker = ChatWorker(self.llm_client, model, self.chat_history)
        self.current_ai_text = []

        self.chat_worker.done.connect(self.on_ai_chat_done)
        self.chat_worker.start()

    def stop_chat_worker(self):
        if hasattr(self, 'chat_worker') and self.chat_worker and self.chat_worker.isRunning():
            self.chat_worker.terminate()
            self.chat_worker.wait(500)
            self.append_chat_bubble("Ассистент", "<span style='color: #e74c3c;'>⏹ Генерация остановлена пользователем.</span>")
        self.btn_send.setVisible(True)
        self.btn_stop.setVisible(False)

    def on_ai_chat_done(self, full_text, success, err_msg):
        self.btn_send.setVisible(True)
        self.btn_stop.setVisible(False)
        if not success:
            err_html = f"<span style='color:red;'><b>Ошибка соединения с нейросетью:</b> {html.escape(err_msg)}<br/><br/>" \
                       f"<i>Убедитесь, что Ollama запущена (команда: <code>ollama run {self.combo_model.currentText()}</code>).</i></span>"
            self.append_chat_bubble("Ассистент", err_html)
            return

        self.chat_history.append({"role": "assistant", "content": full_text})

        # Проверяем, есть ли блоки замены в ответе
        patches = self.editor.extract_patches(full_text)
        if not patches:
            # Проверяем, был ли запрос пользователя прямой командой на замену
            last_user_msg = self.chat_history[-2]["content"] if len(self.chat_history) >= 2 else ""
            replace_patterns = [
                r'(?:замени(?:ть|те)?|поменяй(?:те)?|исправь(?:те)?|сделай(?:те)? замену)\s+(?:в тексте\s+)?(?:слово\s+|фразу\s+|фрагмент\s+)?["\'«](.+?)["\'»]\s+на\s+["\'«](.+?)["\'»]',
                r'(?:замени(?:ть|те)?|поменяй(?:те)?|исправь(?:те)?|сделай(?:те)? замену)\s+(?:в тексте\s+)?(?:слово\s+|фразу\s+|фрагмент\s+)?(\S+)\s+на\s+(\S+)'
            ]
            for pat in replace_patterns:
                m_match = re.search(pat, last_user_msg, re.IGNORECASE)
                if m_match:
                    s_term = m_match.group(1).strip()
                    r_term = m_match.group(2).strip()
                    content = self.editor.load_content()
                    if s_term in content or s_term.lower() in content.lower():
                        if s_term not in content:
                            idx = content.lower().find(s_term.lower())
                            if idx != -1:
                                s_term = content[idx : idx + len(s_term)]
                        patches = [(s_term, r_term)]
                        full_text += f"\n\n```replace\n<<<SEARCH\n{s_term}\n===\n{r_term}\n>>>\n```\n\nВы подтверждаете замену «{s_term}» на «{r_term}» в тексте книги?"
                        break

        formatted_reply = html.escape(full_text).replace('\n', '<br/>')

        if patches:
            self.pending_patches = patches
            self.confirm_frame.setVisible(True)
            self.lbl_confirm_text.setText(f"⚠️ <b>Нейросеть подготовила замену в тексте ({len(patches)} шт.). Подтвердить?</b>")
            preview_html = "<br/><br/><div style='background: #fff8e1; border: 1px solid #ffe082; padding: 10px; border-radius: 6px;'>"
            preview_html += "<b style='color: #e65100;'>❓ Требуется подтверждение замены:</b><br/>"
            for idx, (s, r) in enumerate(patches, 1):
                preview_html += (
                    f"<div style='margin-top: 6px; font-size: 11px;'>"
                    f"<span style='color: #c62828;'>- Было: <code>{html.escape(s[:80])}</code></span><br/>"
                    f"<span style='color: #2e7d32;'>+ Станет: <code>{html.escape(r[:80])}</code></span>"
                    f"</div>"
                )
            preview_html += (
                "<div style='margin-top: 8px; font-weight: bold; color: #333;'>"
                "Нажмите зелёную кнопку <b>«✅ Подтвердить и заменить в тексте»</b> выше или напишите в чат <b>«Да» / «Подтверждаю»</b>."
                "</div></div>"
            )
            formatted_reply += preview_html
        else:
            self.pending_patches = []
            self.confirm_frame.setVisible(False)

        self.append_chat_bubble("Ассистент", formatted_reply)


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    # Исходные пути
    base_dir = os.path.dirname(os.path.abspath(__file__))
    md_file = os.path.join(base_dir, "translated_programming_book.md")
    pdf_file = os.path.join(base_dir, "2018-John Ousterhout-A Philosophy of Software Design (Russian).pdf")

    window = MainWindow(md_file, pdf_file)
    window.show()

    sys.exit(app.exec())


if __name__ == '__main__':
    main()
