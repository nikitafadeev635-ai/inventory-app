"""
Диалог Trouble — указание причин расхождений по ГРУППАМ товаров.
Показывает группы с чистой недостачей (с учётом пересортицы).

v3.1 — Инверсия логики:
  • Галочка снята (по умолчанию): Уважительная причина + ссылка → "Спорный"
  • Галочка ВКЛ: Назначить сотруднику → "Минуса" на него лично
"""
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel,
                             QPushButton, QScrollArea, QWidget,
                             QComboBox, QLineEdit, QSpinBox,
                             QMessageBox, QFrame, QCheckBox)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont

from core.normalization import (REASONS_LESS, REASONS_MORE,
                                 ALL_EXCUSABLE_REASONS)
from gui.styles import SmartShellColors

# Причины, для которых ссылка ОБЯЗАТЕЛЬНА (без неё нельзя подтвердить)
REQUIRED_LINK_REASONS = {
    "Не знаю",
    "Товар украден",
    "Не прошла корректно оплата",
    "Просрочка",
}


class TroubleBlock:
    """Один блок разбиения (количество + причина + ссылка или назначение сотруднику)."""
    def __init__(self, quantity: int = 1, reason: str = "", reference: str = ""):
        self.quantity = quantity
        self.reason = reason
        self.reference = reference
        # 🆕 v3.1 — Режим работы (ИНВЕРТИРОВАН):
        # False (галочка снята, по умолчанию) = режим причины (уваж. причина + ссылка → "Спорный")
        # True  (галочка ВКЛ) = режим назначения сотруднику (минус запишется на него)
        self.is_employee_mode = False
        self.assigned_employee = ""  # ФИО сотрудника (для режима назначения)
        self.assigned_employee_tag = ""   # 🆕 Telegram-тег сотрудника (без @)


class TroubleGroup:
    """Группа товаров с чистой недостачей."""
    def __init__(self, group_name: str, net_delta: int, unit_cost: float,
                 total_stock: int, total_actual: int):
        self.group_name = group_name
        self.net_delta = net_delta
        self.unit_cost = unit_cost
        self.total_stock = total_stock
        self.total_actual = total_actual
        self.status = "less" if net_delta < 0 else "more"
        self.blocks: list = []


class TroubleBlockWidget(QWidget):
    """Виджет одного блока разбиения с двумя режимами работы."""

    def __init__(self, group: TroubleGroup, block: TroubleBlock,
                 employees_cache: list, on_remove, on_changed, parent=None):
        super().__init__(parent)
        self.group = group
        self.block = block
        self._employees_cache = employees_cache or []
        self._on_remove = on_remove
        self._on_changed = on_changed
        self._build_ui()

    def _build_ui(self):
        p = SmartShellColors
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(8, 6, 8, 6)
        main_layout.setSpacing(6)

        # ============================================================
        #  ВЕРХНЯЯ СТРОКА: Переключатель режима + Количество + Удалить
        # ============================================================
        top_row = QHBoxLayout()
        top_row.setSpacing(12)

        # 🆕 Галочка режима (v3.1 — "Назначить сотруднику")
        self.mode_check = QCheckBox("Назначить сотруднику")
        self.mode_check.setChecked(self.block.is_employee_mode)
        self.mode_check.setFont(QFont("Inter", 11, QFont.Weight.Medium))
        self.mode_check.setStyleSheet(f"color: {p.text_primary};")
        self.mode_check.setToolTip(
            "✗ ВЫКЛ (по умолчанию) — уважительная причина + ссылка → идёт в 'Спорный'\n"
            "✓ ВКЛ — назначить конкретному сотруднику → минус запишется ему"
        )
        self.mode_check.stateChanged.connect(self._on_mode_changed)
        top_row.addWidget(self.mode_check)

        top_row.addSpacing(20)

        # Количество
        qty_label = QLabel("Кол-во:")
        qty_label.setFont(QFont("Inter", 11))
        qty_label.setStyleSheet(f"color: {p.text_secondary};")
        top_row.addWidget(qty_label)

        self.qty_spin = QSpinBox()
        self.qty_spin.setRange(1, max(1, abs(self.group.net_delta)))
        self.qty_spin.setValue(self.block.quantity)
        self.qty_spin.setFixedWidth(80)
        self.qty_spin.setStyleSheet(f"""
            QSpinBox {{
                background: {p.bg_item_primary};
                color: {p.text_primary};
                border: 1px solid {p.border_gray_20};
                border-radius: 4px;
                padding: 4px;
            }}
        """)
        self.qty_spin.valueChanged.connect(self._on_field_changed)
        top_row.addWidget(self.qty_spin)

        top_row.addStretch()

        # Кнопка удаления
        self.remove_btn = QPushButton("✕")
        self.remove_btn.setFixedSize(32, 32)
        self.remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove_btn.setStyleSheet("""
            QPushButton {
                background: #dc2626; color: white;
                border: none; border-radius: 4px; font-weight: bold;
            }
            QPushButton:hover { background: #b91c1c; }
        """)
        self.remove_btn.clicked.connect(lambda: self._on_remove(self))
        top_row.addWidget(self.remove_btn)

        main_layout.addLayout(top_row)

        # ============================================================
        #  НИЖНЯЯ СТРОКА: Контейнер режимов
        # ============================================================
        # --- Режим причины (по умолчанию, когда галочка снята) ---
        self.excuse_widget = QWidget()
        excuse_layout = QHBoxLayout(self.excuse_widget)
        excuse_layout.setContentsMargins(0, 0, 0, 0)
        excuse_layout.setSpacing(8)

        reason_label = QLabel("Причина:")
        reason_label.setFont(QFont("Inter", 11))
        reason_label.setStyleSheet(f"color: {p.text_secondary};")
        excuse_layout.addWidget(reason_label)

        self.reason_combo = QComboBox()
        reasons = REASONS_LESS if self.group.status == "less" else REASONS_MORE
        self.reason_combo.addItems(reasons)

        if not self.block.reason:
            if self.group.status == "less" and "Съел" in reasons:
                self.block.reason = "Съел"
            elif reasons:
                self.block.reason = reasons[0]

        if self.block.reason in reasons:
            self.reason_combo.setCurrentText(self.block.reason)

        self.reason_combo.setMinimumWidth(280)
        self.reason_combo.setStyleSheet(f"""
            QComboBox {{
                background: {p.bg_item_primary};
                color: {p.text_primary};
                border: 1px solid {p.border_gray_20};
                border-radius: 4px;
                padding: 4px 8px;
            }}
        """)
        self.reason_combo.currentTextChanged.connect(self._on_field_changed)
        excuse_layout.addWidget(self.reason_combo)

        ref_label = QLabel("Ссылка:")
        ref_label.setFont(QFont("Inter", 11))
        ref_label.setStyleSheet(f"color: {p.text_secondary};")
        excuse_layout.addWidget(ref_label)

        self.ref_edit = QLineEdit()
        self.ref_edit.setPlaceholderText("https://t.me/... или описание")
        self.ref_edit.setText(self.block.reference)
        self.ref_edit.setStyleSheet(f"""
            QLineEdit {{
                background: {p.bg_item_primary};
                color: {p.text_primary};
                border: 1px solid {p.border_gray_20};
                border-radius: 4px;
                padding: 4px 8px;
            }}
        """)
        self.ref_edit.textChanged.connect(self._on_field_changed)
        excuse_layout.addWidget(self.ref_edit, 1)

        # --- Режим назначения сотруднику (когда галочка ВКЛ) ---
        self.employee_widget = QWidget()
        employee_layout = QHBoxLayout(self.employee_widget)
        employee_layout.setContentsMargins(0, 0, 0, 0)
        employee_layout.setSpacing(8)

        emp_label = QLabel("👤 Назначить сотруднику:")
        emp_label.setFont(QFont("Inter", 11, QFont.Weight.Medium))
        emp_label.setStyleSheet("color: #f59e0b;")
        employee_layout.addWidget(emp_label)

        self.employee_combo = QComboBox()
        self.employee_combo.addItem("— выберите сотрудника —", "")
        # 🆕 _employees_cache теперь список словарей {faname, tag}
        for emp in self._employees_cache:
            if isinstance(emp, dict):
                faname = emp.get("faname", "")
                tag = emp.get("tag", "") or ""
            else:
                # Обратная совместимость
                faname = emp
                tag = ""
            # В комбобоксе показываем "ФИО (@тег)" если тег есть
            display_name = f"{faname} (@{tag})" if tag else faname
            # В data храним faname (как было) — для совместимости логики
            self.employee_combo.addItem(display_name, faname)

        # Установить текущее значение если задано
        if self.block.assigned_employee:
            idx = self.employee_combo.findData(self.block.assigned_employee)
            if idx >= 0:
                self.employee_combo.setCurrentIndex(idx)

        self.employee_combo.setMinimumWidth(350)
        self.employee_combo.setStyleSheet(f"""
            QComboBox {{
                background: {p.bg_item_primary};
                color: {p.text_primary};
                border: 2px solid #f59e0b;
                border-radius: 4px;
                padding: 4px 8px;
                font-weight: 500;
            }}
        """)
        self.employee_combo.currentIndexChanged.connect(self._on_field_changed)
        employee_layout.addWidget(self.employee_combo, 1)

        employee_layout.addStretch()

        # Контейнер для двух режимов
        modes_container = QHBoxLayout()
        modes_container.addWidget(self.excuse_widget)
        modes_container.addWidget(self.employee_widget)
        main_layout.addLayout(modes_container)

        # Применяем начальный режим
        self._apply_mode_visibility()

    def _on_mode_changed(self, state):
        """Переключение между режимами."""
        self.block.is_employee_mode = (state == Qt.CheckState.Checked.value)
        self._apply_mode_visibility()
        self._on_field_changed()

    def _apply_mode_visibility(self):
        """Показывает/скрывает виджеты в зависимости от режима.
        
        v3.1:
        - is_employee_mode = False (галочка снята) → режим причины
        - is_employee_mode = True  (галочка стоит) → режим назначения сотруднику
        """
        if self.block.is_employee_mode:
            # Галочка стоит → Назначить сотруднику
            self.excuse_widget.setVisible(False)
            self.employee_widget.setVisible(True)
        else:
            # Галочка снята → Уважительная причина (по умолчанию)
            self.excuse_widget.setVisible(True)
            self.employee_widget.setVisible(False)

    def _on_field_changed(self, *args):
        """Обновляет данные блока."""
        self.block.quantity = self.qty_spin.value()
        if self.block.is_employee_mode:
            # 🎯 Режим назначения сотруднику (галочка ВКЛ)
            self.block.assigned_employee = self.employee_combo.currentData() or ""
            # 🆕 Ищем тег сотрудника в кеше
            self.block.assigned_employee_tag = ""
            for emp in self._employees_cache:
                if isinstance(emp, dict) and emp.get("faname") == self.block.assigned_employee:
                    self.block.assigned_employee_tag = emp.get("tag", "") or ""
                    break
            self.block.reason = f"Назначено: {self.block.assigned_employee}" if self.block.assigned_employee else "Назначено сотруднику"
            self.block.reference = ""
        else:
            # 🎯 Режим причины (галочка ВЫКЛ — по умолчанию)
            self.block.reason = self.reason_combo.currentText()
            self.block.reference = self.ref_edit.text().strip()
            self.block.assigned_employee = ""

        self._update_reference_visual()
        self._on_changed()

    def _update_reference_visual(self):
        """Визуальная индикация состояния."""
        p = SmartShellColors

        if self.block.is_employee_mode:
            # 🎯 Режим назначения сотруднику (галочка ВКЛ)
            if not self.block.assigned_employee:
                self.employee_combo.setStyleSheet(f"""
                    QComboBox {{
                        background: {p.bg_item_primary};
                        color: {p.text_primary};
                        border: 2px solid #e74c3c;
                        border-radius: 4px;
                        padding: 4px 8px;
                        font-weight: 500;
                    }}
                """)
                self.employee_combo.setToolTip("⚠️ Выберите сотрудника")
            else:
                self.employee_combo.setStyleSheet(f"""
                    QComboBox {{
                        background: {p.bg_item_primary};
                        color: {p.text_primary};
                        border: 2px solid #10b981;
                        border-radius: 4px;
                        padding: 4px 8px;
                        font-weight: 500;
                    }}
                """)
                self.employee_combo.setToolTip(f"✓ Минус будет списан с {self.block.assigned_employee}")

            # Сбрасываем стиль ссылки
            self.ref_edit.setStyleSheet(f"""
                QLineEdit {{
                    background: {p.bg_item_primary};
                    color: {p.text_primary};
                    border: 1px solid {p.border_gray_20};
                    border-radius: 4px;
                    padding: 4px 8px;
                }}
            """)
        else:
            # 🎯 Режим причины (галочка ВЫКЛ — по умолчанию)
            reason = self.block.reason
            reference = self.block.reference.strip()

            if reason in REQUIRED_LINK_REASONS and not reference:
                self.ref_edit.setStyleSheet(f"""
                    QLineEdit {{
                        background: {p.bg_item_primary};
                        color: {p.text_primary};
                        border: 2px solid #e74c3c;
                        border-radius: 4px;
                        padding: 4px 8px;
                    }}
                """)
                self.ref_edit.setToolTip("⚠️ Обязательно укажите ссылку для этой причины")
            else:
                self.ref_edit.setStyleSheet(f"""
                    QLineEdit {{
                        background: {p.bg_item_primary};
                        color: {p.text_primary};
                        border: 1px solid {p.border_gray_20};
                        border-radius: 4px;
                        padding: 4px 8px;
                    }}
                """)
                self.ref_edit.setToolTip("")

            self.employee_combo.setStyleSheet(f"""
                QComboBox {{
                    background: {p.bg_item_primary};
                    color: {p.text_primary};
                    border: 2px solid #f59e0b;
                    border-radius: 4px;
                    padding: 4px 8px;
                    font-weight: 500;
                }}
            """)

    def is_valid(self) -> tuple:
        """Проверяет валидность блока."""
        if self.block.is_employee_mode:
            # 🎯 Режим назначения: сотрудник должен быть выбран
            if not self.block.assigned_employee:
                return False, "Выберите сотрудника для назначения минуса"
        else:
            # 🎯 Режим причины: проверка ссылки для обязательных причин
            reason = self.block.reason
            reference = self.block.reference.strip()

            if reason in REQUIRED_LINK_REASONS and not reference:
                return False, f"Для причины '{reason}' обязательна ссылка"

            if reason in ALL_EXCUSABLE_REASONS and not reference:
                return False, f"Для причины '{reason}' обязательна ссылка"

        return True, ""


class TroubleGroupWidget(QWidget):
    """Виджет группы с блоками разбиения."""

    def __init__(self, group: TroubleGroup, employees_cache: list,
                 on_changed, parent=None):
        super().__init__(parent)
        self.group = group
        self._employees_cache = employees_cache or []
        self._on_changed = on_changed
        self._block_widgets: list = []
        self._build_ui()

        if not self.group.blocks:
            self._add_block(TroubleBlock(quantity=abs(self.group.net_delta)))

    def _build_ui(self):
        p = SmartShellColors
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        self.setStyleSheet(f"""
            TroubleGroupWidget {{
                background: {p.bg_item_primary};
                border: 1px solid {p.border_gray_20};
                border-radius: 8px;
                margin: 4px 0;
            }}
        """)

        header = QHBoxLayout()

        icon = "🔴" if self.group.status == "less" else "🔵"
        type_text = "Недостача" if self.group.status == "less" else "Избыток"

        title_label = QLabel(
            f"{icon} <b>{self.group.group_name}</b>"
        )
        title_label.setFont(QFont("Inter", 14))
        title_label.setStyleSheet(f"color: {p.text_primary}; background: transparent;")
        header.addWidget(title_label)

        header.addStretch()

        detail_label = QLabel(
            f"Учёт: {self.group.total_stock} → Факт: {self.group.total_actual} | "
            f"Чистая {type_text.lower()}: <b>{abs(self.group.net_delta)} шт</b> × "
            f"{self.group.unit_cost:.0f}₽ = "
            f"<b>{abs(self.group.net_delta) * self.group.unit_cost:.0f}₽</b>"
        )
        detail_label.setFont(QFont("Inter", 11))
        detail_label.setStyleSheet(f"color: {p.text_secondary}; background: transparent;")
        header.addWidget(detail_label)

        layout.addLayout(header)

        self.blocks_container = QVBoxLayout()
        self.blocks_container.setSpacing(4)
        layout.addLayout(self.blocks_container)

        bottom = QHBoxLayout()

        self.remainder_label = QLabel("")
        self.remainder_label.setFont(QFont("Inter", 11))
        self.remainder_label.setStyleSheet(f"color: {p.text_secondary}; background: transparent;")
        bottom.addWidget(self.remainder_label)

        bottom.addStretch()

        self.add_btn = QPushButton("+ Добавить блок")
        self.add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_btn.setStyleSheet("""
            QPushButton {
                background: rgba(44, 135, 253, 0.15);
                color: #2C87FD;
                border: 1px solid #2C87FD;
                border-radius: 4px;
                padding: 6px 16px;
            }
            QPushButton:hover { background: rgba(44, 135, 253, 0.25); }
        """)
        self.add_btn.clicked.connect(self._on_add_block)
        bottom.addWidget(self.add_btn)

        layout.addLayout(bottom)

    def _add_block(self, block=None):
        if block is None:
            default_reason = "Съел" if self.group.status == "less" else (
                REASONS_MORE[0] if REASONS_MORE else ""
            )
            block = TroubleBlock(quantity=1, reason=default_reason)

        self.group.blocks.append(block)

        widget = TroubleBlockWidget(
            self.group, block,
            employees_cache=self._employees_cache,
            on_remove=self._on_remove_block,
            on_changed=self._update_remainder,
        )
        self._block_widgets.append(widget)
        self.blocks_container.addWidget(widget)
        self._update_remainder()

    def _on_add_block(self):
        self._add_block()

    def _on_remove_block(self, widget):
        if len(self._block_widgets) <= 1:
            QMessageBox.warning(self, "Нельзя удалить", "Должен остаться хотя бы один блок.")
            return

        if widget.block in self.group.blocks:
            self.group.blocks.remove(widget.block)

        if widget in self._block_widgets:
            self._block_widgets.remove(widget)
        self.blocks_container.removeWidget(widget)
        widget.deleteLater()

        self._update_remainder()

    def _update_remainder(self):
        total_qty = sum(b.quantity for b in self.group.blocks)
        required = abs(self.group.net_delta)
        remainder = required - total_qty

        if remainder == 0:
            self.remainder_label.setText(f"✓ Разбито полностью: {total_qty}/{required}")
            self.remainder_label.setStyleSheet("color: #10b981; background: transparent; font-weight: bold;")
        elif remainder > 0:
            self.remainder_label.setText(f"⚠ Осталось разбить: {remainder} из {required}")
            self.remainder_label.setStyleSheet("color: #f59e0b; background: transparent; font-weight: bold;")
        else:
            self.remainder_label.setText(f"✗ Превышение: {total_qty}/{required}")
            self.remainder_label.setStyleSheet("color: #ef4444; background: transparent; font-weight: bold;")

        self._on_changed()


class TroubleDialog(QDialog):
    """Диалог указания причин расхождений по ГРУППАМ."""

    def __init__(self, client, all_items: list, compensation_groups: list,
                 total_cost: float, parent=None):
        super().__init__(parent)
        self.client = client  # Для загрузки списка сотрудников
        self.all_items = all_items
        self.compensation_groups = compensation_groups
        self.total_cost = total_cost
        self._group_widgets: list = []
        self._result = {}
        self._employees_cache: list = []  # Кеш ФИО сотрудников

        self.setWindowTitle("Причины расхождений")
        self.setMinimumSize(1100, 700)
        self.resize(1200, 800)

        # Формируем TroubleGroup из compensation_groups
        self._trouble_groups: list = []
        for g in compensation_groups:
            net_delta = g.get("net_delta", 0)
            if net_delta == 0:
                continue
            liability_items = g.get("liability_items", abs(net_delta))
            liability_value = g.get("liability_value", 0)
            unit_cost = liability_value / liability_items if liability_items > 0 else 0

            total_stock = sum(
                p.stock for p in g.get("minus_products", []) + g.get("plus_products", [])
            )
            total_actual = sum(
                (p.actual or 0) for p in g.get("minus_products", []) + g.get("plus_products", [])
            )

            self._trouble_groups.append(TroubleGroup(
                group_name=g["group_name"],
                net_delta=net_delta,
                unit_cost=unit_cost,
                total_stock=total_stock,
                total_actual=total_actual,
            ))

        # Загружаем список сотрудников
        self._load_employees_cache()

        self._build_ui()

    def _load_employees_cache(self):
        """Загружает список сотрудников для режима назначения."""
        try:
            if self.client and hasattr(self.client, 'search_employees'):
                employees = self.client.search_employees("")
                self._employees_cache = employees or []
                print(f"[TroubleDialog] ✓ Загружено {len(self._employees_cache)} сотрудников для назначения")
            else:
                self._employees_cache = []
        except Exception as e:
            print(f"[TroubleDialog] ⚠ Ошибка загрузки сотрудников: {e}")
            self._employees_cache = []

    def _build_ui(self):
        p = SmartShellColors
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(24, 24, 24, 24)

        title = QLabel("Указание причин расхождений")
        title.setFont(QFont("Inter", 20, QFont.Weight.Bold))
        layout.addWidget(title)

        info = QLabel(
            f"Групп с чистой недостачей: <b>{len(self._trouble_groups)}</b> &nbsp;|&nbsp; "
            f"💰 Общая сумма: <b>{self.total_cost:.2f} ₽</b>"
        )
        info.setFont(QFont("Inter", 13))
        info.setStyleSheet(f"color: {p.text_secondary};")
        layout.addWidget(info)

        # 🆕 v3.1: Обновлённая подсказка
        hint = QLabel(
            "Показаны группы с учётом пересортицы (плюсы и минусы внутри бренда компенсируются).\n"
            "Разбейте чистую недостачу на блоки.\n"
            "☐ <b>Без галочки (по умолчанию)</b> — уважительная причина + ссылка → идёт в 'Спорный' (к проверке).\n"
            "☑ <b>Назначить сотруднику</b> — минус запишется конкретному сотруднику в его карточку 'Минуса'.\n"
            "Базовая причина для недостач — 'Съел' (ссылка не требуется)."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {p.text_disable}; font-size: 12px;")
        layout.addWidget(hint)

        # СНАЧАЛА создаём summary (до заполнения групп!)
        summary_frame = QFrame()
        summary_frame.setStyleSheet(f"""
            QFrame {{
                background: {p.bg_item_primary};
                border: 1px solid {p.border_gray_20};
                border-radius: 8px;
                padding: 12px;
            }}
        """)
        summary_layout = QHBoxLayout(summary_frame)

        self.summary_not_sure = QLabel("💰 Общий минус: 0 ₽")
        self.summary_not_sure.setFont(QFont("Inter", 12, QFont.Weight.Bold))
        self.summary_not_sure.setStyleSheet("color: #ef4444; background: transparent;")
        summary_layout.addWidget(self.summary_not_sure)

        summary_layout.addStretch()

        self.summary_excused = QLabel("🔍 Спорный: 0 ₽")
        self.summary_excused.setFont(QFont("Inter", 12, QFont.Weight.Bold))
        self.summary_excused.setStyleSheet("color: #f59e0b; background: transparent;")
        summary_layout.addWidget(self.summary_excused)

        summary_layout.addStretch()

        self.summary_employee = QLabel("👤 На сотрудниках: 0 ₽")
        self.summary_employee.setFont(QFont("Inter", 12, QFont.Weight.Bold))
        self.summary_employee.setStyleSheet("color: #8b5cf6; background: transparent;")
        summary_layout.addWidget(self.summary_employee)

        summary_layout.addStretch()

        self.summary_total = QLabel("💳 К оплате: 0 ₽")
        self.summary_total.setFont(QFont("Inter", 12, QFont.Weight.Bold))
        self.summary_total.setStyleSheet("color: #10b981; background: transparent;")
        summary_layout.addWidget(self.summary_total)

        # Скроллируемая область с группами
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        scroll_content = QWidget()
        self.groups_layout = QVBoxLayout(scroll_content)
        self.groups_layout.setSpacing(12)
        self.groups_layout.setContentsMargins(4, 4, 4, 4)

        for group in self._trouble_groups:
            widget = TroubleGroupWidget(
                group,
                employees_cache=self._employees_cache,
                on_changed=self._update_summary,
            )
            self._group_widgets.append(widget)
            self.groups_layout.addWidget(widget)

        self.groups_layout.addStretch()
        scroll.setWidget(scroll_content)
        layout.addWidget(scroll, 1)

        layout.addWidget(summary_frame)

        # Кнопки
        bottom = QHBoxLayout()

        self.confirm_btn = QPushButton("✓  Подтвердить и сохранить")
        self.confirm_btn.setFont(QFont("Inter", 14, QFont.Weight.Medium))
        self.confirm_btn.setMinimumHeight(48)
        self.confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.confirm_btn.clicked.connect(self._on_confirm)
        bottom.addWidget(self.confirm_btn)

        bottom.addStretch()

        self.cancel_btn = QPushButton("Отмена")
        self.cancel_btn.setProperty("variant", "secondary")
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.clicked.connect(self.reject)
        bottom.addWidget(self.cancel_btn)

        layout.addLayout(bottom)

        self._update_summary()

    def _update_summary(self):
        """Пересчитывает финансовые итоги по всем блокам."""
        total_minus = 0.0
        disputed = 0.0
        employee_total = 0.0  # Сумма назначенных на сотрудников

        for widget in self._group_widgets:
            for block in widget.group.blocks:
                value = block.quantity * widget.group.unit_cost

                # Все недостачи идут в total_minus
                if widget.group.status == "less":
                    total_minus += value

                    if block.is_employee_mode:
                        # 🎯 Режим назначения сотруднику (галочка ВКЛ)
                        if block.assigned_employee:
                            employee_total += value
                    else:
                        # 🎯 Режим причины (галочка ВЫКЛ — по умолчанию)
                        is_excusable = (
                            block.reason in ALL_EXCUSABLE_REASONS and
                            bool(block.reference.strip())
                        )
                        if is_excusable:
                            disputed += value

        to_pay = total_minus - disputed - employee_total

        if hasattr(self, 'summary_not_sure') and self.summary_not_sure is not None:
            self.summary_not_sure.setText(f"💰 Общий минус: {total_minus:.2f} ₽")
            self.summary_excused.setText(f"🔍 Спорный: {disputed:.2f} ₽")
            self.summary_employee.setText(f"👤 На сотрудниках: {employee_total:.2f} ₽")
            self.summary_total.setText(f"💳 К оплате: {to_pay:.2f} ₽")

        self._update_confirm_button_state()

    def _update_confirm_button_state(self):
        """
        Обновляет состояние кнопки "Подтвердить и сохранить".
        Блокирует если есть обязательные причины без ссылок или сотрудник не выбран.
        """
        if not hasattr(self, 'confirm_btn') or self.confirm_btn is None:
            return

        all_valid = True

        for widget in self._group_widgets:
            for bw in widget._block_widgets:
                valid, _ = bw.is_valid()
                if not valid:
                    all_valid = False
                    break
            if not all_valid:
                break

        if all_valid:
            self.confirm_btn.setEnabled(True)
            self.confirm_btn.setStyleSheet("""
                QPushButton {
                    background: #2C87FD;
                    color: white;
                    border: none;
                    border-radius: 6px;
                    padding: 12px 24px;
                    font-weight: 600;
                }
                QPushButton:hover {
                    background: #1a6fd4;
                }
                QPushButton:pressed {
                    background: #0f5ba8;
                }
            """)
            self.confirm_btn.setToolTip("Подтвердить и сохранить причины расхождений")
        else:
            self.confirm_btn.setEnabled(False)
            self.confirm_btn.setStyleSheet("""
                QPushButton {
                    background: #555555;
                    color: #999999;
                    border: none;
                    border-radius: 6px;
                    padding: 12px 24px;
                    font-weight: 600;
                }
                QPushButton:hover {
                    background: #555555;
                }
            """)
            # 🆕 v3.1: обновлённый tooltip
            self.confirm_btn.setToolTip(
                "⚠️ Заполните все обязательные поля:\n"
                "• Режим причины (без галочки): ссылки для 'Не знаю',\n"
                "  'Товар украден', 'Не прошла оплата', 'Просрочка'\n"
                "• Режим назначения (с галочкой): выберите сотрудника"
            )

    def _on_confirm(self):
        """
        Обработчик нажатия кнопки "Подтвердить и сохранить".

        ЛОГИКА РАСЧЁТА (v3.1 — инвертированная):
        - totalMinus: общая сумма всех недостач (DISPOSAL)
        - disputed: сумма на проверке (уважительная причина + ссылка)
        - employee_total: сумма назначенная сотрудникам
        - toPay: к оплате = totalMinus - disputed - employee_total
        """
        # 1. Проверка разбиения
        for widget in self._group_widgets:
            total_qty = sum(b.quantity for b in widget.group.blocks)
            required = abs(widget.group.net_delta)
            if total_qty != required:
                QMessageBox.warning(
                    self, "Ошибка разбиения",
                    f"Группа '{widget.group.group_name}' разбита не полностью:\n"
                    f"Нужно: {required}, разбито: {total_qty}"
                )
                return

        # 2. Проверка валидности блоков
        for widget in self._group_widgets:
            for bw in widget._block_widgets:
                valid, msg = bw.is_valid()
                if not valid:
                    QMessageBox.warning(
                        self, "Ошибка валидации",
                        f"Группа '{widget.group.group_name}':\n{msg}"
                    )
                    return

        # 3. РАСЧЁТ И ФОРМИРОВАНИЕ ДАННЫХ
        total_minus_value = 0.0      # 💰 ОБЩИЙ минус
        disputed_value = 0.0         # 🔍 Спорный (уважительные со ссылкой)
        add_value = 0.0              # 🔵 Избытки
        trouble_operations = []
        all_ref = []
        employee_liabilities = []    # Список для режима назначения

        for widget in self._group_widgets:
            g = widget.group
            op_type = "DISPOSAL" if g.status == "less" else "ADD"

            for block in g.blocks:
                value = block.quantity * g.unit_cost

                if block.is_employee_mode:
                    # ====================================================
                    # 🎯 РЕЖИМ НАЗНАЧЕНИЯ СОТРУДНИКУ (галочка ВКЛ)
                    # ====================================================
                    if block.assigned_employee:
                        if op_type == "DISPOSAL":
                            total_minus_value += value
                            employee_liabilities.append({
                                "group_name": g.group_name,
                                "employee": block.assigned_employee,
                                "employee_tag": block.assigned_employee_tag,  # 🆕
                                "quantity": block.quantity,
                                "cost": g.unit_cost,
                                "value": value,
                            })

                        trouble_operations.append({
                            "product_id": 0,
                            "product_title": g.group_name,
                            "quantity": block.quantity,
                            "cost": g.unit_cost,
                            "operation_type": op_type,
                            "reason": f"Назначено: {block.assigned_employee}",
                            "reference": "",
                            "is_excusable": False,
                            "mode": "employee",
                            "assigned_employee": block.assigned_employee,
                            "assigned_employee_tag": block.assigned_employee_tag,  # 🆕
                        })
                else:
                    # ====================================================
                    # 🎯 РЕЖИМ ПРИЧИНЫ (галочка ВЫКЛ — по умолчанию)
                    # ====================================================
                    is_excusable = (
                        block.reason in ALL_EXCUSABLE_REASONS and
                        bool(block.reference.strip())
                    )

                    if op_type == "DISPOSAL":
                        total_minus_value += value

                        if is_excusable:
                            disputed_value += value
                            all_ref.append({
                                "group_name": g.group_name,
                                "quantity": block.quantity,
                                "cost": g.unit_cost,
                                "value": value,
                                "operation_type": op_type,
                                "reason": block.reason,
                                "reference": block.reference,
                            })
                    elif op_type == "ADD":
                        add_value += value
                        if is_excusable:
                            all_ref.append({
                                "group_name": g.group_name,
                                "quantity": block.quantity,
                                "cost": g.unit_cost,
                                "value": value,
                                "operation_type": op_type,
                                "reason": block.reason,
                                "reference": block.reference,
                            })

                    trouble_operations.append({
                        "product_id": 0,
                        "product_title": g.group_name,
                        "quantity": block.quantity,
                        "cost": g.unit_cost,
                        "operation_type": op_type,
                        "reason": block.reason,
                        "reference": block.reference,
                        "is_excusable": is_excusable,
                        "mode": "excuse",
                        "assigned_employee": "",
                        "assigned_employee_tag": "",  # 🆕
                    })

        total_minus_value = round(total_minus_value, 2)
        disputed_value = round(disputed_value, 2)
        employee_value = round(sum(l["value"] for l in employee_liabilities), 2)
        to_pay_value = round(total_minus_value - disputed_value - employee_value, 2)
        add_value = round(add_value, 2)

        # 4. Сбор allitemDis
        allitem_dis = []
        for g in self.compensation_groups:
            for p in g.get("minus_products", []) + g.get("plus_products", []):
                if p.actual is not None and p.actual != p.stock:
                    allitem_dis.append({
                        "product_id": p.id,
                        "title": p.title,
                        "group": g["group_name"],
                        "stock": p.stock,
                        "actual": p.actual,
                        "delta": p.actual - p.stock,
                        "cost": getattr(p, 'cost', 0) or 0,
                        "net_group_delta": g["net_delta"],
                        "liability_value": g["liability_value"],
                    })

        # 5. Финальное подтверждение
        msg = (
            f"Итоговый расчёт:\n\n"
            f"💰 <b>Общий минус:</b> {total_minus_value:.2f} ₽\n"
            f"🔍 <b>Из них спорных (на проверке):</b> {disputed_value:.2f} ₽\n"
            f"👤 <b>Назначено сотрудникам:</b> {employee_value:.2f} ₽\n"
            f"💳 <b>К оплате администратором:</b> {to_pay_value:.2f} ₽\n"
        )

        if add_value > 0:
            msg += f"\n🔵 <b>Избытки (ADD):</b> {add_value:.2f} ₽\n"

        msg += (
            f"\n📎 Ссылок для проверки: {len(all_ref)}\n"
            f"👥 Назначений сотрудникам: {len(employee_liabilities)}\n\n"
            f"Сохранить и продолжить?"
        )

        reply = QMessageBox.question(
            self, "Подтверждение итогов", msg,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        # 6. Формирование результата
        self._result = {
            # Legacy поля (совместимость):
            "cost": self.total_cost,
            "costTrouble": to_pay_value,
            "costDisTrouble": disputed_value,

            # Новые поля:
            "totalMinus": total_minus_value,
            "disputed": disputed_value,
            "toPay": to_pay_value,
            "addValue": add_value,

            # Детализация:
            "trouble_operations": trouble_operations,
            "allRef": all_ref,
            "allitemTrouble": self.all_items,
            "allitemDis": allitem_dis,

            # Назначения на сотрудников (для отправки в Google Sheets)
            "employee_liabilities": employee_liabilities,
        }
        self.accept()

    def get_result(self) -> dict:
        return self._result