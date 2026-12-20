# -*- coding: utf-8 -*-
"""
editor_engine.py - Движок управления текстом книги, секциями, диффами и резервными копиями.
"""

import os
import re
import shutil
import time

class BookEditorEngine:
    def __init__(self, md_path):
        self.md_path = md_path
        self.undo_stack = []
        self.redo_stack = []
        self.backup_dir = os.path.join(os.path.dirname(os.path.abspath(md_path)), ".backups")
        os.makedirs(self.backup_dir, exist_ok=True)

    def set_file(self, new_md_path):
        self.md_path = new_md_path
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.backup_dir = os.path.join(os.path.dirname(os.path.abspath(new_md_path)), ".backups")
        os.makedirs(self.backup_dir, exist_ok=True)

    def load_content(self):
        if not os.path.exists(self.md_path):
            return ""
        with open(self.md_path, 'r', encoding='utf-8') as f:
            return f.read()

    def save_content(self, new_content, save_undo=True):
        current_content = self.load_content()
        if save_undo and current_content != new_content:
            self.undo_stack.append(current_content)
            self.redo_stack.clear()
            # Ограничим стек отмены 20 шагами
            if len(self.undo_stack) > 20:
                self.undo_stack.pop(0)

            # Сохраняем резервную копию на диск
            timestamp = time.strftime("%Y%m%d_%H%M%S")
            backup_file = os.path.join(self.backup_dir, f"book_backup_{timestamp}.md")
            try:
                with open(backup_file, 'w', encoding='utf-8') as bf:
                    bf.write(current_content)
            except Exception:
                pass

        with open(self.md_path, 'w', encoding='utf-8') as f:
            f.write(new_content)

    def can_undo(self):
        return len(self.undo_stack) > 0

    def undo(self):
        if not self.can_undo():
            return False, "История отмены пуста"
        current_content = self.load_content()
        prev_content = self.undo_stack.pop()
        self.redo_stack.append(current_content)
        self.save_content(prev_content, save_undo=False)
        return True, "Изменение успешно отменено"

    def can_redo(self):
        return len(self.redo_stack) > 0

    def redo(self):
        if not self.can_redo():
            return False, "История повтора пуста"
        current_content = self.load_content()
        next_content = self.redo_stack.pop()
        self.undo_stack.append(current_content)
        self.save_content(next_content, save_undo=False)
        return True, "Изменение повторено"

    def get_sections(self):
        """
        Возвращает список глав и подразделов для быстрой навигации.
        [{'title': str, 'level': int, 'line_no': int}]
        """
        content = self.load_content()
        lines = content.splitlines()
        sections = []
        for idx, line in enumerate(lines):
            line_str = line.strip()
            if line_str.startswith('# ') and not line_str.startswith('##'):
                sections.append({'title': line_str[2:], 'level': 1, 'line': idx + 1})
            elif line_str.startswith('## '):
                sections.append({'title': line_str[3:], 'level': 2, 'line': idx + 1})
            elif line_str.startswith('### '):
                sections.append({'title': line_str[4:], 'level': 3, 'line': idx + 1})
        return sections

    def get_chapter_text(self, chapter_query):
        """
        Возвращает текст определенной главы по ключевому слову или номеру (например, 'Глава 4' или '7.').
        """
        content = self.load_content()
        lines = content.splitlines()
        found_start = -1
        found_end = -1

        query = chapter_query.strip().lower()

        for idx, line in enumerate(lines):
            l_lower = line.lower()
            if line.startswith('## ') and (query in l_lower):
                found_start = idx
                break

        if found_start == -1:
            return None, "Глава не найдена"

        for idx in range(found_start + 1, len(lines)):
            if lines[idx].startswith('## ') or lines[idx].startswith('# '):
                found_end = idx
                break

        if found_end == -1:
            found_end = len(lines)

        chapter_lines = lines[found_start:found_end]
        return "\n".join(chapter_lines), f"Строки {found_start+1} - {found_end}"

    def extract_patches(self, text):
        """
        Извлекает все блоки замены из текста нейросети.
        Возвращает список кортежей [(search_str, replace_str), ...]
        """
        if not text:
            return []

        # 1. Формат с тройными обратными кавычками и <<<SEARCH ... === ... >>>
        alt_pattern = re.compile(r'```(?:replace|diff|patch)?\s*[\r\n]+<<<SEARCH\s*[\r\n]+([\s\S]*?)===([\s\S]*?)>>>\s*[\r\n]*```', re.DOTALL)
        matches = alt_pattern.findall(text)

        # 2. Формат <<<SEARCH ... === ... >>> без внешних кавычек
        if not matches:
            pattern = re.compile(r'<<<SEARCH\s*[\r\n]+([\s\S]*?)===([\s\S]*?)>>>', re.DOTALL)
            matches = pattern.findall(text)

        # 3. Формат Git-diff/Aider: <<<<<<< SEARCH ... ======= ... >>>>>>>
        if not matches:
            git_pattern = re.compile(r'<{5,9}\s*SEARCH\s*[\r\n]+([\s\S]*?)={5,9}\s*[\r\n]+([\s\S]*?)>{5,9}', re.DOTALL)
            matches = git_pattern.findall(text)

        # 4. Формат [SEARCH] ... [REPLACE] ... [/REPLACE]
        if not matches:
            tag_pattern = re.compile(r'\[SEARCH\]\s*[\r\n]+([\s\S]*?)\[REPLACE\]\s*[\r\n]+([\s\S]*?)(?:\[/REPLACE\]|\Z)', re.DOTALL)
            matches = tag_pattern.findall(text)

        results = []
        for s, r in matches:
            results.append((s.strip(), r.strip()))
        return results

    def apply_single_patch(self, search_str, replace_str):
        """
        Применяет одиночную замену search_str -> replace_str к файлу книги.
        Возвращает (success: bool, message: str)
        """
        content = self.load_content()
        content_norm = content.replace('\r\n', '\n')
        search_norm = search_str.replace('\r\n', '\n').strip()
        replace_norm = replace_str.replace('\r\n', '\n').strip()

        if not search_norm:
            return False, "Пустой блок поиска"

        # 1. Прямое точное совпадение
        if search_norm in content_norm:
            new_content = content_norm.replace(search_norm, replace_norm, 1)
            self.save_content(new_content)
            return True, f"Успешно заменен фрагмент: «{search_norm[:40]}...»"

        # 2. Поиск с нормализацией кавычек, тире и пробелов
        def normalize_typo(s):
            s = re.sub(r'[«»“”"]', '"', s)
            s = re.sub(r'[—–]', '-', s)
            s = s.replace('\xa0', ' ')
            s = re.sub(r'[ \t]+', ' ', s)
            return s

        content_typo = normalize_typo(content_norm)
        search_typo = normalize_typo(search_norm)

        idx_typo = content_typo.find(search_typo)
        if idx_typo != -1:
            lines_search = [normalize_typo(l.strip()) for l in search_norm.splitlines() if l.strip()]
            if lines_search:
                first_target = lines_search[0]
                last_target = lines_search[-1]
                lines_content = content_norm.splitlines(keepends=True)
                start_line_idx = -1
                end_line_idx = -1
                for i, l in enumerate(lines_content):
                    if normalize_typo(l.strip()) == first_target:
                        start_line_idx = i
                        break
                if start_line_idx != -1:
                    for j in range(start_line_idx, len(lines_content)):
                        if normalize_typo(lines_content[j].strip()) == last_target:
                            end_line_idx = j
                            break
                    if end_line_idx != -1:
                        prefix = "".join(lines_content[:start_line_idx])
                        suffix = "".join(lines_content[end_line_idx + 1:])
                        new_content = prefix + replace_norm + ("\n" if not suffix.startswith("\n") else "") + suffix
                        self.save_content(new_content)
                        return True, f"Успешно найден и заменен фрагмент (с нормализацией типографики)"

        # 3. Нечеткий построчный поиск
        lines_search = [l.strip() for l in search_norm.splitlines() if l.strip()]
        if lines_search:
            first_line = lines_search[0]
            last_line = lines_search[-1]
            idx1 = content_norm.find(first_line)
            if idx1 != -1:
                idx2 = content_norm.find(last_line, idx1)
                if idx2 != -1:
                    new_content = content_norm[:idx1] + replace_norm + content_norm[idx2 + len(last_line):]
                    self.save_content(new_content)
                    return True, "Успешно сопоставлен и обновлен блок (нечеткий поиск)"

        return False, f"Не удалось найти фрагмент для замены: «{search_norm[:40]}...»"

    def extract_and_apply_patches(self, ai_reply_text):
        """
        Ищет в ответе нейросети блоки замены и применяет их к файлу.
        Возвращает (applied_count: int, log_messages: list)
        """
        matches = self.extract_patches(ai_reply_text)
        if not matches:
            return 0, []

        applied = 0
        logs = []

        for search_clean, replace_clean in matches:
            ok, msg = self.apply_single_patch(search_clean, replace_clean)
            if ok:
                applied += 1
            logs.append(msg)

        return applied, logs
