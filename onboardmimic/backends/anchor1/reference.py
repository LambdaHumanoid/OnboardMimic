"""Anchor sparse-reference facade; no GMR or inference imports in OM gateway."""
import time
from onboardmimic.backends.reference.reference import Reference as WorkerReference
from .resources import python


class Reference(WorkerReference):
    worker_module = 'onboardmimic.backends.anchor1.reference_worker'
    worker_interpreter = staticmethod(python)

    def button(self):
        with self.lock:
            return None if self.error else (self.packet or {}).get('button')

    def trigger(self, side):
        with self.lock:
            packet = self.packet or {}
            if self.error or packet.get("error") or not packet.get("calibrated"):
                return None
            if not 0 <= packet.get("source_age_ms", 1e9) + (time.monotonic()-self.at)*1000 < 200:
                return None
            return packet.get("triggers", {}).get(side)

    def snapshot(self):
        with self.lock:
            packet, at, error = dict(self.packet or {}), self.at, self.error
        packet.pop('button', None)
        packet.pop("triggers", None)
        packet['source_age_ms'] = packet.get('source_age_ms',1e9)+max(0,time.monotonic()-at)*1000
        ready = bool(packet.get('schema') == 'om.anchor.sparse.v1' and packet.get('calibrated')
                     and not packet.get('error') and not error and packet['source_age_ms'] < 200
                     and len(packet.get('positions',[])) == 5)
        reason = "等待 PICO 全身数据" if packet else "正在加载人体追踪"
        if packet.get('standby') and packet.get('body_ready'):
            reason = "PICO 已连接，启动控制器后启用人体映射"
        if packet.get("calibrated") is False:
            reason = "Anchor 1 内置骨架加载失败"
        return dict(ready=ready, reason=error or ("" if ready else reason), reference=packet)
