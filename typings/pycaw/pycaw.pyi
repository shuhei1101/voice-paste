"""既定の再生デバイスの音量。"""

class IAudioEndpointVolume:
    """再生デバイスのマスター音量。"""

    def GetMasterVolumeLevelScalar(self) -> float: ...
    def SetMasterVolumeLevelScalar(self, level: float, event_context: None) -> None: ...

class _Device:
    """再生デバイス。"""

    EndpointVolume: IAudioEndpointVolume

class AudioUtilities:
    """再生デバイスを取る。"""

    @staticmethod
    def GetSpeakers() -> _Device: ...
