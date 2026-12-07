{attribute 'qualified_only'}
VAR_GLOBAL
    // The desktop writes ONLY requestGuard and stRequest via a guarded commit.
    udiRequestGuard : UDINT;
    stRequest : ST_IFOV_HmiRequest;
    // Desktop reads statusGuard, stStatus, statusGuard and accepts a stable even guard.
    udiStatusGuard : UDINT;
    stStatus : ST_IFOV_HmiStatus;
    // Engineering-only commissioning switches. The desktop cannot write these.
    xAxisDebugCommissioned : BOOL := FALSE;
    xGalvoDebugCommissioned : BOOL := FALSE;
    xLaserDebugCommissioned : BOOL := FALSE;
    // Internal signals. Only MAIN_IFOV_CONSOLE writes these.
    xAxisOverride, xManualGalvoActive, xManualGalvoEnable : BOOL;
    xManualLaserActive, xManualLaserPrepare, xManualLaserRequest, xManualLaserReset : BOOL;
    xLaserIoValid : BOOL;
    uiManualPower : UINT;
    lrManualGalvoX, lrManualGalvoY : LREAL;
    iManualGalvoX, iManualGalvoY : INT;
END_VAR
