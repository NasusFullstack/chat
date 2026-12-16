"""로그인 화면 - 서버 주소/계정/SSL 설정과 공용서버 목록.

주의: 이 모듈은 themed_get_text/themed_question/themed_warning/_flash_taskbar_icon/
_shake_window를 호출하는데, 이 5개는 테스트가 gui_client 모듈에 직접 몽키패치하는 대상이다.
그래서 모듈 맨 위에서 바인딩하지 않고 호출하는 메서드 "본문 안에서" `import gui_client`를 한 뒤
`gui_client.xxx(...)`로 조회한다. 맨 위에 두면 PyInstaller 빌드에서 순환참조로 크래시가 난다
(자세한 이유는 gui_client.py 상단 주석 참고).
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout,
                               QWidget)

import login_prefs
import server_registry
from gui import irc_format
from gui import availability
from gui.theme import APP_TITLE, DEFAULT_PLAIN_PORT, DEFAULT_SSL_PORT
from version import APP_VERSION

# 마우스를 올리면 뜨는 설명(A-016). 비밀번호·채널 비밀번호를 SSL 일 때만 보내게 바뀐 것을 미리 알린다
SSL_TIP = ("켜면 주고받는 글과 비밀번호를 암호화합니다(권장).\n"
           "끄면 같은 와이파이에서 엿볼 수 있어, 비밀번호와 채널 비밀번호는 보내지 않습니다.")
# 접속할 곳을 바꾸면 비밀번호 칸이 저절로 비는 것(F05·A42)을 미리 알린다 - 모르면 칸이 왜 비었나 헷갈린다
PASSWORD_CLEARS_TIP = "접속할 곳(주소·포트·암호화 등)을 바꾸면 이 칸을 비웁니다. 다른 서버로 비밀번호가 가지 않게요."
IRC_PASSWORD_TIP = ("서버 계정(NickServ 등) 비밀번호예요. 없으면 비워 두세요.\n"
                    "「SSL 암호화 사용」을 켰을 때만 보냅니다.\n" + PASSWORD_CLEARS_TIP)


class LoginPage(QWidget):
    def __init__(self, on_submit, on_cancel):
        super().__init__()
        self.on_submit = on_submit
        self.on_cancel = on_cancel
        layout = QVBoxLayout()
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(10)

        box = QVBoxLayout()
        box.setSpacing(8)
        title = QLabel(f"{APP_TITLE} 접속")
        title.setObjectName("title")
        box.addWidget(title)

        # 어느 버전을 쓰고 있는지 한눈에 보이게(문의 받을 때 버전부터 확인하게 되므로)
        version_label = QLabel(f"v{APP_VERSION}")
        version_label.setObjectName("hint")
        box.addWidget(version_label)

        self.protocol_combo = QComboBox()
        # 세 쪽을 다 **보여주되**, 지금 막아둔 쪽은 흐리게 해서 못 고르게 한다
        # (gui/availability.py). 아예 빼버리면 "그 기능 없어졌나" 하고, 고를 수 있게
        # 두면 "눌렀는데 안 붙는다"가 된다
        self.protocol_combo.addItem("춥채팅 서버", "server")
        self.protocol_combo.addItem("실제 IRC 서버", "irc")
        self.protocol_combo.addItem("친구 채팅 서버 (커스텀)", "custom")
        self._lock_blocked_protocols()
        self.protocol_combo.currentIndexChanged.connect(self._on_protocol_changed)
        box.addWidget(self.protocol_combo)

        self.server_combo = QComboBox()
        self.server_combo.currentIndexChanged.connect(self._on_server_selected)
        box.addWidget(self.server_combo)

        server_btn_row = QHBoxLayout()
        register_server_btn = QPushButton("공용서버 등록")
        register_server_btn.setObjectName("secondary")
        register_server_btn.clicked.connect(self._register_server)
        delete_server_btn = QPushButton("선택 서버 삭제")
        delete_server_btn.setObjectName("secondary")
        delete_server_btn.clicked.connect(self._delete_server)
        server_btn_row.addWidget(register_server_btn)
        server_btn_row.addWidget(delete_server_btn)
        box.addLayout(server_btn_row)

        # 주소·포트는 **비워서 시작한다.** 채워지는 것은 이 기기에 저장해둔 것뿐이다
        # (지난번 접속 / '공용서버 등록'으로 적어둔 서버). 미리 박아두면 다른 서버를
        # 쓰는 사람이 매번 지우고 다시 쳐야 하고, 모르는 사이에 엉뚱한 곳에 붙는다
        self.host_input = QLineEdit()
        self.host_input.setPlaceholderText("서버 주소")
        box.addWidget(self.host_input)

        self.port_input = QLineEdit()
        self.port_input.setPlaceholderText("포트")
        box.addWidget(self.port_input)

        self.ssl_checkbox = QCheckBox("SSL 암호화 사용 (권장, 포트 6697)")
        self.ssl_checkbox.setToolTip(SSL_TIP)
        # 기본은 켜둔다 - 평문으로 붙으면 대화와 비밀번호가 그대로 오간다
        self.ssl_checkbox.setChecked(True)
        self.ssl_checkbox.toggled.connect(self._on_ssl_toggled)
        box.addWidget(self.ssl_checkbox)

        cert_row = QHBoxLayout()
        self.cert_input = QLineEdit()
        self.cert_input.setPlaceholderText("cert.pem 경로 (없으면 비워둠)")
        self.cert_browse_btn = QPushButton("찾아보기")
        self.cert_browse_btn.setObjectName("secondary")
        self.cert_browse_btn.clicked.connect(self._browse_cert)
        cert_row.addWidget(self.cert_input)
        cert_row.addWidget(self.cert_browse_btn)
        box.addLayout(cert_row)

        # 설명은 짧게. 길게 적으면 칸을 넘쳐 잘리고(실측: 68px 필요한데 칸은 40px),
        # 로그인 화면에 스크롤까지 생긴다. 자세한 것은 필요할 때 안내 문구로 알려준다
        hint = QLabel("※ 자주 쓰는 서버는 '공용서버 등록'으로 저장해두세요.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        box.addWidget(hint)

        self.user_input = QLineEdit()
        self.user_input.setPlaceholderText("아이디")
        box.addWidget(self.user_input)

        self.pw_input = QLineEdit()
        self.pw_input.setPlaceholderText("비밀번호")
        self.pw_input.setEchoMode(QLineEdit.EchoMode.Password)
        # 접속 대상(주소·포트·인증서·종류·암호화)을 사람이 바꾸면 비밀번호 칸을 비운다.
        # 안 그러면 A 서버 비밀번호가 B 서버로 나간다(F05·A42). 프로그램이 채울 때
        # (지난 접속 복원)는 textEdited 가 안 나와서 그대로다
        for field in (self.host_input, self.port_input, self.cert_input):
            field.textEdited.connect(self.pw_input.clear)
        self.protocol_combo.currentIndexChanged.connect(self.pw_input.clear)
        self.ssl_checkbox.clicked.connect(self.pw_input.clear)
        # 아이디/비밀번호 칸에서 Enter로 바로 로그인
        self.pw_input.returnPressed.connect(lambda: self.on_submit("login"))
        self.user_input.returnPressed.connect(lambda: self.on_submit("login"))
        box.addWidget(self.pw_input)

        self.auto_login_checkbox = QCheckBox("자동로그인 (다음에 앱을 열면 바로 로그인)")
        box.addWidget(self.auto_login_checkbox)

        btn_row = QHBoxLayout()
        self.login_btn = QPushButton("로그인")
        self.login_btn.clicked.connect(lambda: self.on_submit("login"))
        self.register_btn = QPushButton("회원가입")
        self.register_btn.setObjectName("secondary")
        self.register_btn.clicked.connect(lambda: self.on_submit("register"))
        self.cancel_btn = QPushButton("연결 취소")
        self.cancel_btn.setObjectName("secondary")
        self.cancel_btn.clicked.connect(self.on_cancel)
        self.cancel_btn.setVisible(False)
        btn_row.addWidget(self.login_btn)
        btn_row.addWidget(self.register_btn)
        btn_row.addWidget(self.cancel_btn)
        box.addLayout(btn_row)

        self.status_label = QLabel("")
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.status_label.setObjectName("status_err")
        self.status_label.setWordWrap(True)
        box.addWidget(self.status_label)

        container = QFrame()
        container.setObjectName("card")   # 로그인/채널 화면의 카드 - QSS에서 테두리/여백을 줌
        container.setLayout(box)
        container.setFixedWidth(360)

        # 로그인 폼은 항목이 많아서 창을 최소 크기로 줄이면 카드가 잘림(실측: 582px 필요,
        # 최소 창에선 486px만 확보). 스크롤 영역에 담아 어떤 창 크기에서도 다 볼 수 있게 함
        holder = QWidget()
        holder_layout = QVBoxLayout(holder)
        holder_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        holder_layout.setContentsMargins(0, 12, 0, 12)
        holder_layout.addWidget(container)

        scroll = QScrollArea()
        scroll.setObjectName("plainScroll")  # 테두리/배경 없는 스크롤 영역(QSS에서 처리)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(holder)
        layout.addWidget(scroll)
        self.setLayout(layout)

        self._reload_servers()
        # 이 시점엔 user_input/pw_input 등 관련 위젯이 전부 만들어져 있어야
        # _on_protocol_changed가 안전하게 실행됨 (그래서 protocol_combo 생성 시점이
        # 아니라 __init__ 맨 마지막에서 기본값을 IRC로 바꿈)
        self.protocol_combo.setCurrentIndex(self.protocol_combo.findData("irc"))
        self._load_saved_prefs()

    def _load_saved_prefs(self):
        """예전에 로그인했던 아이디/서버 정보를 미리 채워둠. 자동로그인을 켜둔 적이
        있으면 비밀번호까지 채우고 체크박스도 켜서, MainWindow가 이어서 자동으로
        로그인을 시도할 수 있게 함(비밀번호는 자동로그인을 켠 경우에만 저장돼있음)"""
        prefs = login_prefs.load()
        if not prefs:
            return
        # 예전에 평문으로 저장된 접속은 보안 접속으로 올려준다(같은 서버의 보안 포트가
        # 열려 있는 것을 확인하고 기본값을 바꿨다 - 쓰던 사람도 따라오게)
        prefs = login_prefs.upgrade_to_secure(prefs)
        # **막힌 쪽인지 먼저 본다.** 지난번에 서버 채팅으로 들어갔다면 주소가 그쪽의
        # 고정 자리(chupchat:0)라서, 그대로 채우면 IRC 주소 칸에 그게 들어간다.
        # 아이디도 IRC 닉네임으로 쓰면 엉뚱한 이름으로 붙으므로 **아무것도 안 채운다**
        if not availability.protocol_enabled(prefs.get("protocol") or "irc"):
            self.show_status(
                f"{availability.PROTOCOL_BLOCKED_TEXT} 지난번 접속은 지우지 않고 두었습니다.",
                error=False)
            return
        if prefs.get("host"):
            self.host_input.setText(prefs["host"])
        if prefs.get("port"):
            self.port_input.setText(str(prefs["port"]))
        if "ssl" in prefs:
            self.ssl_checkbox.setChecked(bool(prefs["ssl"]))
        if prefs.get("cert_path"):
            self.cert_input.setText(prefs["cert_path"])
        self._select_protocol(prefs.get("protocol") or "irc")
        if prefs.get("user_id"):
            self.user_input.setText(prefs["user_id"])
        if prefs.get("auto_login"):
            # IRC는 비밀번호 없이 접속하는 게 보통이라(NickServ 비번은 선택),
            # 비밀번호가 비어있어도 자동로그인 자체는 걸려야 함 - password 존재 여부로
            # 게이트를 걸면 안 됨
            self.pw_input.setText(prefs.get("password", ""))
            self.auto_login_checkbox.setChecked(True)

    def _reload_servers(self, select_name: str | None = None):
        self.server_combo.blockSignals(True)
        self.server_combo.clear()
        self.server_combo.addItem("직접 입력", None)
        select_index = 0
        for i, s in enumerate(server_registry.load_servers(), start=1):
            self.server_combo.addItem(f"{s['name']} ({s['host']}:{s['port']})", s)
            if select_name and s["name"] == select_name:
                select_index = i
        self.server_combo.setCurrentIndex(select_index)
        self.server_combo.blockSignals(False)

    # 서버 채팅에서 **숨기는 입력들.** 우리 서버 하나뿐이라 사람이 적을 것이 없다 -
    # 적게 두면 오타로 "왜 안 되지"가 생기고 그 오타를 기억까지 해버린다
    _SERVER_HIDDEN = ("server_combo", "host_input", "port_input", "cert_input",
                      "cert_btn", "ssl_checkbox", "save_server_btn")

    def _lock_blocked_protocols(self):
        """막아둔 쪽을 **흐리게** 하고 못 고르게 한다(보이기는 한다)."""
        model = self.protocol_combo.model()
        for i in range(self.protocol_combo.count()):
            if availability.protocol_enabled(self.protocol_combo.itemData(i)):
                continue
            item = model.item(i)
            item.setEnabled(False)
            item.setToolTip(availability.PROTOCOL_BLOCKED_TEXT)

    def _select_protocol(self, protocol: str) -> bool:
        """그쪽을 고른다. **막아둔 쪽이면 안 고르고** 거짓을 돌려준다."""
        if not availability.protocol_enabled(protocol):
            return False
        index = self.protocol_combo.findData(protocol)
        if index < 0:
            return False
        self.protocol_combo.setCurrentIndex(index)
        return True

    def _on_protocol_changed(self, index: int):
        protocol = self.protocol_combo.itemData(index)
        # 흐린 항목은 눌러도 안 골라지지만, 코드가 바꾸는 길(저장해둔 서버 고르기 등)이
        # 따로 있다. 어느 길로 왔든 막힌 쪽이면 IRC 로 되돌린다
        if not availability.protocol_enabled(protocol):
            self.show_status(availability.PROTOCOL_BLOCKED_TEXT)
            self.protocol_combo.setCurrentIndex(self.protocol_combo.findData("irc"))
            return
        is_irc = protocol == "irc"
        is_server = protocol == "server"

        if is_irc:
            self.user_input.setPlaceholderText("닉네임")
            self.pw_input.setPlaceholderText("서버 계정 비밀번호 (없으면 비워두세요)")
            self.pw_input.setToolTip(IRC_PASSWORD_TIP)
        else:
            self.user_input.setPlaceholderText("아이디")
            self.pw_input.setPlaceholderText("비밀번호")
            self.pw_input.setToolTip(PASSWORD_CLEARS_TIP)
        self.register_btn.setVisible(not is_irc)
        self.login_btn.setText("접속" if is_irc else "로그인")

        # 주소·포트·인증서·SSL 은 서버 채팅에서 의미가 없다(늘 같은 주소, 늘 wss)
        for name in self._SERVER_HIDDEN:
            widget = getattr(self, name, None)
            if widget is not None:
                widget.setVisible(not is_server)

    def _on_server_selected(self, index: int):
        data = self.server_combo.itemData(index)
        if data and not availability.protocol_enabled(data.get("protocol", "custom")):
            # 막아둔 쪽(커스텀 등)으로 저장해둔 서버다. 주소만 채우면 IRC 로 그 주소에
            # 붙으려 해서 엉뚱하게 실패한다 - 고르지 않은 것으로 되돌린다
            self.show_status(availability.PROTOCOL_BLOCKED_TEXT)
            self.server_combo.blockSignals(True)
            self.server_combo.setCurrentIndex(0)
            self.server_combo.blockSignals(False)
            return
        if data:
            self.pw_input.clear()
            self.host_input.setText(data["host"])
            self.port_input.setText(str(data["port"]))
            self.cert_input.setText(data.get("cert_path", ""))
            self.ssl_checkbox.setChecked(data.get("ssl", True))
            proto_index = self.protocol_combo.findData(data.get("protocol", "custom"))
            if proto_index >= 0:
                self.protocol_combo.setCurrentIndex(proto_index)

    def _on_ssl_toggled(self, checked: bool):
        self.cert_input.setEnabled(checked)
        self.cert_browse_btn.setEnabled(checked)
        # 표준 포트 둘 사이를 오갈 때만 바꿔준다. **빈 칸은 채우지 않는다** - 저장해둔
        # 것만 채운다는 약속을 여기서 깨면 결국 기본 포트가 다시 박힌다
        current_port = self.port_input.text().strip()
        if current_port in (DEFAULT_SSL_PORT, DEFAULT_PLAIN_PORT):
            self.port_input.setText(DEFAULT_SSL_PORT if checked else DEFAULT_PLAIN_PORT)

    def _register_server(self):
        host = self.host_input.text().strip()
        port = self.port_input.text().strip()
        if not host or not port:
            self.show_status("서버 주소와 포트를 먼저 입력하세요.")
            return
        try:
            port = int(port)
        except ValueError:
            self.show_status("포트는 숫자여야 합니다.")
            return
        if not 1 <= port <= 65535:
            # 0·65536 같은 값이 공용 서버 목록에 올라가면 고를 때마다 실패한다(F23)
            self.show_status("포트는 1~65535 사이여야 합니다.")
            self.port_input.setFocus()
            return
        import gui_client  # 지연 import - 이유는 파일 맨 위 docstring 참고
        name, ok = gui_client.themed_get_text(self, "공용서버 등록", "서버 이름:")
        name = name.strip()
        if not ok or not name:
            return
        use_ssl = self.ssl_checkbox.isChecked()
        cert_path = self.cert_input.text().strip().strip('"').strip("'") if use_ssl else ""
        protocol = self.protocol_combo.currentData()
        server_registry.add_server(name, host, port, cert_path, ssl=use_ssl, protocol=protocol)
        self._reload_servers(select_name=name)
        self.show_status(f"'{name}' 서버가 등록되었습니다. 다음부터 목록에서 바로 선택할 수 있어요.", error=False)

    def _delete_server(self):
        import gui_client  # 지연 import - 이유는 파일 맨 위 docstring 참고
        data = self.server_combo.itemData(self.server_combo.currentIndex())
        if not data:
            self.show_status("삭제할 서버를 목록에서 선택하세요.")
            return
        if not gui_client.themed_question(self, "서버 삭제", f"'{data['name']}' 서버를 목록에서 삭제할까요?"):
            return
        server_registry.remove_server(data["name"])
        self._reload_servers()
        self.show_status(f"'{data['name']}' 서버를 삭제했습니다.", error=False)

    def _browse_cert(self):
        path, _ = QFileDialog.getOpenFileName(self, "cert.pem 선택", "", "PEM Files (*.pem);;All Files (*)")
        if path:
            self.cert_input.setText(path)

    def show_status(self, text: str, error: bool = True):
        """상태 문구 표시. error=False면 오류색(빨강) 대신 안내색(회색)으로 보여줌.

        구분이 필요한 이유: IRC 서버가 접속 중에 보내는 안내(예: "hostname을 못 찾아
        IP 주소를 대신 씁니다")나 "연결 중..." 같은 진행 문구까지 빨간 글씨로 나와서
        아무 문제가 없는데도 오류가 난 것처럼 보였음.

        기본값을 True로 둔 이유: 새로 추가되는 호출부가 표시를 빠뜨렸을 때 진짜 오류를
        조용히 감추는 쪽보다, 안내가 좀 눈에 띄는 쪽이 안전하기 때문.
        """
        # 서버가 색을 입혀 보낸 안내도 여기서는 서식을 못 쓴다 - 글자만 남긴다
        self.status_label.setText(irc_format.strip(text))
        # 글자가 길면 칸도 그만큼 늘어나야 한다. 고정 높이로 두면 뒷줄이 잘려서
        # "왜 안 되는지" 설명하는 문장이 정작 안 보인다(실측: 94px 필요한데 칸은 67px)
        fitted = self.status_label.heightForWidth(max(1, self.status_label.width()))
        if fitted > 0:
            self.status_label.setMinimumHeight(fitted)
        name = "status_err" if error else "status_info"
        if self.status_label.objectName() != name:
            self.status_label.setObjectName(name)
            # objectName을 바꾸면 스타일시트를 다시 먹여야 색이 반영됨
            self.status_label.style().unpolish(self.status_label)
            self.status_label.style().polish(self.status_label)

    def set_connecting(self, connecting: bool):
        self.login_btn.setEnabled(not connecting)
        self.register_btn.setEnabled(not connecting)
        self.cancel_btn.setVisible(connecting)

    def get_values(self):
        return {
            "host": self.host_input.text().strip(),
            "port": self.port_input.text().strip(),
            "cert_path": self.cert_input.text().strip().strip('"').strip("'"),
            "ssl": self.ssl_checkbox.isChecked(),
            "protocol": self.protocol_combo.currentData(),
            "user_id": self.user_input.text().strip(),
            "password": self.pw_input.text(),
            "auto_login": self.auto_login_checkbox.isChecked(),
        }
