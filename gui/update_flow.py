"""자동 업데이트 진행 흐름 (GUI 어댑터 쪽).

updater.py는 "무엇을 어떻게 받고 적용하는가"만 알고, 여기서는 그 진행 상황을 시작화면에
보여주는 역할만 함. 예전에는 이 로직이 gui_client.py(진입점)에 있으면서 별도 모달 창을
띄웠는데, 로그인 화면 위에 갑자기 창이 덮이는 어색한 흐름이라 시작화면에 통합함.
"""
import sys

from version import IS_BETA

from PySide6.QtWidgets import QApplication


def check_and_apply(startup_page) -> bool:
    """새 버전이 있으면 받아서 적용을 시작하고 True를 반환(곧 프로세스가 종료됨).

    업데이트가 없거나, 확인/다운로드/적용 중 뭐라도 실패하면 False를 반환해서 평소처럼
    앱이 계속 뜨게 함 - 업데이트 기능 때문에 실행 자체가 막히면 안 되므로.
    """
    if not getattr(sys, "frozen", False):
        return False  # 소스로 실행 중이면 git pull로 갱신하면 되므로 자동 업데이트 안 함

    if IS_BETA:
        # 테스트 버전은 스스로 갱신하지 않는다. 자동 업데이트가 받아오는 것은 '정식 최신
        # 버전'이라, 그대로 두면 테스트 버전이 실행되자마자 정식 버전으로 덮여 사라진다.
        # 테스트 버전은 받은 사람이 직접 받아서 쓰는 물건이다
        return False

    import updater

    try:
        info = updater.check_for_update()
    except Exception:  # noqa: BLE001 - 업데이트 확인 때문에 앱이 안 켜지면 안 된다(A21)
        return False
    if info is None or info.get("kind") != "installer":
        # zip 통째 교체는 사용자 자료를 지워서 쓰지 않는다(A20)
        return False

    # **받기 전에** 시도를 적는다(A23) - 받다가 매번 실패하는 버전도 세 번이면 건너뛴다.
    # 전에는 받은 뒤에만 적어서, 받기 실패가 되풀이되면 켤 때마다 다시 받았다
    updater.record_update_attempt(info["version"])

    startup_page.set_status(f"새 버전 {info['version']}을(를) 받는 중...")
    startup_page.show_progress(0)
    QApplication.processEvents()

    def on_progress(read: int, total: int):
        startup_page.show_progress(int(read / total * 100) if total else 0)
        QApplication.processEvents()

    try:
        package_path = updater.download_update(
            info["download_url"], progress_cb=on_progress,
            suffix=".exe", sha256=info.get("sha256", ""),
        )
    except Exception:  # noqa: BLE001
        startup_page.hide_progress()
        startup_page.set_status("업데이트를 받지 못했습니다. 현재 버전으로 시작합니다.")
        QApplication.processEvents()
        return False

    startup_page.set_status("업데이트 적용 중... 곧 다시 시작됩니다.")
    startup_page.show_progress(100)
    QApplication.processEvents()

    try:
        # 인스톨러 방식만 쓴다 - 폴더 통째 move는 파일 하나만 잠겨도 전부 실패하는데
        # 인스톨러는 파일 단위로 처리해서 그 상황에서도 성공함(실측 확인)
        updater.apply_installer_and_relaunch(package_path)
        # 성공하면 위에서 프로세스가 끝나므로 여기 도달하지 않음
    except Exception:  # noqa: BLE001
        startup_page.hide_progress()
        startup_page.set_status("업데이트를 적용하지 못했습니다. 현재 버전으로 시작합니다.")
        QApplication.processEvents()
        return False
    return True
