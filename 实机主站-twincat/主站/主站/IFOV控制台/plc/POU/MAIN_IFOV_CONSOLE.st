PROGRAM MAIN_IFOV_CONSOLE
VAR
    fbGate : FB_IFOV_HmiGate;
    fbAxis : FB_IFOV_ManualAxis;
    fbPulse : FB_IFOV_TestPulse;
    fbGalvo : FB_IFOV_GalvoLink;
    stRequest, rCandidate : ST_IFOV_HmiRequest;
    udiGuard, udiScan : UDINT;
    xSnapshot, xAxisIo, xGalvoIo, xLaserIo, xGalvoCfg, xTargetValid : BOOL;
    xGalvoEnable, xLaserPrepare, xLaserReset, xWasOwned, xSuppress, xCleanup : BOOL;
    uiMode, uiCmd, uiResult, uiPower : UINT;
    lrX, lrY, lrCodeX, lrCodeY : LREAL;
    ulNow : ULINT;
END_VAR
// IMPLEMENTATION_START
ulNow := F_GetActualDcTime64() / ULINT#100;
GVL_IFOV.Axis.ReadStatus();
udiGuard := GVL_IFOV_HMI.udiRequestGuard;
rCandidate := GVL_IFOV_HMI.stRequest;
xSnapshot := (udiGuard <> UDINT#0) AND ((udiGuard MOD UDINT#2) = UDINT#0)
    AND (udiGuard = GVL_IFOV_HMI.udiRequestGuard)
    AND (rCandidate.udiMagic = UDINT#16#514F5649) AND (rCandidate.uiVersion = UINT#1)
    AND F_IFOV_HmiNumberOk(rCandidate.lrPosition) AND F_IFOV_HmiNumberOk(rCandidate.lrVelocity)
    AND F_IFOV_HmiNumberOk(rCandidate.lrStep) AND F_IFOV_HmiNumberOk(rCandidate.lrGalvoX) AND F_IFOV_HmiNumberOk(rCandidate.lrGalvoY)
    AND (rCandidate.uiFlags <= UINT#7) AND (rCandidate.uiPower <= UINT#1000);
IF xSnapshot THEN stRequest := rCandidate; END_IF;
fbGate(xSnapshotOk := xSnapshot,
    xResourcesIdle := NOT GVL_IFOV.xBusy AND NOT GVL_IFOV.xLoadBusy AND NOT GVL_IFOV.xPreflightBusy
        AND NOT fbAxis.xActive AND NOT GVL_IFOV.Axis.Status.ExtSetPointGenEnabled
        AND (GVL_IFOV.Axis.Status.StandStill OR NOT GVL_IFOV.xNcPowered),
    udiSession := stRequest.udiSession, udiHeartbeat := stRequest.udiHeartbeat, udiCommandId := stRequest.udiCommandId,
    uiRequestedMode := stRequest.uiMode, uiCommand := stRequest.uiCommand, ulNow100ns := ulNow);
uiMode := fbGate.uiMode; uiCmd := fbGate.uiAcceptedCommand;
xAxisIo := GVL_IFOV_HMI.xAxisDebugCommissioned AND (GVL_IFOV.wMasterDevState = WORD#0)
    AND (GVL_IFOV.uiAxisEcState = UINT#8) AND NOT GVL_IFOV.xAxisWcInvalid;
xGalvoIo := GVL_IFOV_HMI.xGalvoDebugCommissioned AND (GVL_IFOV.wMasterDevState = WORD#0)
    AND (GVL_IFOV.uiGalvoEcState = UINT#8) AND NOT GVL_IFOV.xGalvoWcInvalid;
xLaserIo := GVL_IFOV_HMI.xLaserDebugCommissioned AND (GVL_IFOV.wMasterDevState = WORD#0)
    AND (GVL_IFOV.uiLaserEcState = UINT#8) AND NOT GVL_IFOV.xLaserWcInvalid;
fbGalvo(xIoValid := xGalvoIo, xEnabled := xGalvoEnable, uiStatus := GVL_IFOV.iGalvoStatus,
    uiAck := GVL_IFOV.iGalvoAck, uiCounter := GVL_IFOV.iGalvoFrames,
    uiPreviousSent := GVL_IFOV.qGalvoSequence, ulNow100ns := ulNow);

IF xWasOwned AND NOT fbGate.xOwned THEN xCleanup := TRUE; END_IF;
xSuppress := fbGate.xOwned OR xWasOwned OR fbAxis.xActive OR fbGate.xStop OR xCleanup;
IF xSuppress THEN
    // The HMI is the only command producer while it holds a lease.
    GVL_IFOV.xLoad := FALSE; GVL_IFOV.xValidate := FALSE; GVL_IFOV.xStart := FALSE;
    GVL_IFOV.xReset := FALSE; GVL_IFOV.xStop := fbGate.xStop;
    IF NOT fbGate.xOwned OR (uiMode <> UINT#40) THEN
        GVL_IFOV.xAxisEnable := FALSE;
        // Let the core's Stop transition finish with its locked permissions.
        // The Stop flag and state 70 already suppress mark and trajectory feed.
        IF NOT GVL_IFOV.xBusy THEN
            GVL_IFOV.xMotionPermit := FALSE; GVL_IFOV.xLaserMode := FALSE; GVL_IFOV.xLaserPermit := FALSE;
        END_IF;
    END_IF;
END_IF;
IF fbGate.xCommandPulse THEN uiResult := UINT#0;
ELSIF fbGate.uiReject <> UINT#0 THEN uiResult := fbGate.uiReject; END_IF;
xLaserReset := FALSE;
IF fbGate.xCommandPulse AND (uiCmd = UINT#1) THEN
    xGalvoEnable := FALSE; xLaserPrepare := FALSE; xTargetValid := FALSE;
    uiPower := UINT#0;
END_IF;

GVL_IFOV_HMI.xAxisOverride := (fbGate.xOwned AND (uiMode = UINT#10)) OR fbAxis.xActive;
IF GVL_IFOV_HMI.xAxisOverride THEN
    fbAxis(Axis := GVL_IFOV.Axis, xOwner := fbGate.xOwned AND (uiMode = UINT#10),
        xIoValid := xAxisIo, xCommissioned := GVL_IFOV_HMI.xAxisDebugCommissioned,
        xCommand := fbGate.xCommandPulse AND (uiMode = UINT#10), uiCommand := uiCmd,
        xStop := fbGate.xStop, lrPosition := stRequest.lrPosition, lrVelocity := stRequest.lrVelocity,
        lrStep := stRequest.lrStep, stCfg := GVL_IFOV.stConfig);
    IF fbGate.xCommandPulse AND (uiMode = UINT#10) AND (uiCmd >= UINT#10) THEN uiResult := fbAxis.uiResult; END_IF;
END_IF;

xGalvoCfg := GVL_IFOV_HMI.xGalvoDebugCommissioned AND GVL_IFOV.stConfig.xGalvoCalibrationVerified
    AND F_IFOV_HmiNumberOk(GVL_IFOV.stConfig.lrGalvoScaleX) AND F_IFOV_HmiNumberOk(GVL_IFOV.stConfig.lrGalvoScaleY)
    AND F_IFOV_HmiNumberOk(GVL_IFOV.stConfig.lrGalvoZeroX) AND F_IFOV_HmiNumberOk(GVL_IFOV.stConfig.lrGalvoZeroY)
    AND F_IFOV_HmiNumberOk(GVL_IFOV.stConfig.lrGalvoLimit);
IF xGalvoCfg THEN
    xGalvoCfg := (ABS(GVL_IFOV.stConfig.lrGalvoScaleX) > LREAL#0.0)
        AND (ABS(GVL_IFOV.stConfig.lrGalvoScaleY) > LREAL#0.0)
        AND (GVL_IFOV.stConfig.lrGalvoLimit > LREAL#0.0) AND (GVL_IFOV.stConfig.lrGalvoLimit <= LREAL#32767.0);
END_IF;
IF fbGate.xOwned AND (uiMode = UINT#20) AND fbGate.xCommandPulse THEN
    IF uiCmd = UINT#22 THEN xGalvoEnable := FALSE;
    ELSIF (uiCmd = UINT#20) OR (uiCmd = UINT#21) THEN
        IF NOT xGalvoIo OR NOT xGalvoCfg OR NOT fbGalvo.xQualified THEN uiResult := UINT#200;
        ELSIF uiCmd = UINT#20 THEN
            lrCodeX := stRequest.lrGalvoX * GVL_IFOV.stConfig.lrGalvoScaleX + GVL_IFOV.stConfig.lrGalvoZeroX;
            lrCodeY := stRequest.lrGalvoY * GVL_IFOV.stConfig.lrGalvoScaleY + GVL_IFOV.stConfig.lrGalvoZeroY;
            IF (ABS(lrCodeX) > GVL_IFOV.stConfig.lrGalvoLimit) OR (ABS(lrCodeY) > GVL_IFOV.stConfig.lrGalvoLimit) THEN uiResult := UINT#201;
            ELSE
                lrX := stRequest.lrGalvoX; lrY := stRequest.lrGalvoY; xTargetValid := TRUE;
                GVL_IFOV_HMI.iManualGalvoX := LREAL_TO_INT(lrCodeX); GVL_IFOV_HMI.iManualGalvoY := LREAL_TO_INT(lrCodeY);
            END_IF;
        ELSIF NOT xTargetValid THEN uiResult := UINT#202;
        ELSE xGalvoEnable := TRUE;
        END_IF;
    END_IF;
END_IF;
IF NOT fbGate.xOwned OR (uiMode <> UINT#20) OR NOT xGalvoIo OR NOT xGalvoCfg OR fbGalvo.xFault OR fbGate.xStop THEN xGalvoEnable := FALSE; END_IF;
GVL_IFOV_HMI.xManualGalvoActive := fbGate.xOwned AND (uiMode = UINT#20);
GVL_IFOV_HMI.xManualGalvoEnable := xGalvoEnable;
GVL_IFOV_HMI.lrManualGalvoX := lrX; GVL_IFOV_HMI.lrManualGalvoY := lrY;

IF fbGate.xOwned AND (uiMode = UINT#30) AND fbGate.xCommandPulse THEN
    IF uiCmd = UINT#30 THEN xLaserReset := TRUE; xLaserPrepare := FALSE;
    ELSIF uiCmd = UINT#32 THEN xLaserPrepare := FALSE;
    ELSIF uiCmd = UINT#31 THEN
        IF NOT xLaserIo OR NOT GVL_IFOV.xLaserInterlockLinked OR NOT GVL_IFOV.xLaserHardwarePermit
            OR NOT GVL_IFOV.xLaserTimingVerified OR NOT GVL_IFOV.xLaserHeartbeatProtectionVerified THEN uiResult := UINT#300;
        ELSIF (stRequest.uiPower < UINT#2) OR (stRequest.uiPower > UINT#1000) THEN uiResult := UINT#301;
        ELSIF NOT GVL_IFOV.xLaserOffConfirmed OR xLaserPrepare THEN uiResult := UINT#302;
        ELSE uiPower := stRequest.uiPower; xLaserPrepare := TRUE; END_IF;
    END_IF;
END_IF;
IF NOT fbGate.xOwned OR (uiMode <> UINT#30) OR NOT xLaserIo OR fbGate.xStop
    OR (stRequest.udiSession <> fbGate.udiOwnerSession) THEN xLaserPrepare := FALSE; END_IF;
IF fbGate.xOwned AND (uiMode = UINT#30) THEN GVL_IFOV.xLaserPermit := xLaserPrepare; END_IF;
GVL_IFOV_HMI.xManualLaserActive := fbGate.xOwned AND (uiMode = UINT#30);
GVL_IFOV_HMI.xManualLaserPrepare := xLaserPrepare;
GVL_IFOV_HMI.xManualLaserReset := xLaserReset;
GVL_IFOV_HMI.xLaserIoValid := xLaserIo;
GVL_IFOV_HMI.uiManualPower := uiPower;
fbPulse(xEnabled := xLaserPrepare AND fbGate.xOwned AND (stRequest.udiSession = fbGate.udiOwnerSession),
    xReady := GVL_IFOV.uiLaserState = UINT#60, xHold := (stRequest.uiFlags AND UINT#1) <> UINT#0,
    xStop := fbGate.xStop, ulNow100ns := ulNow);
GVL_IFOV_HMI.xManualLaserRequest := fbPulse.xRequest;

IF fbGate.xOwned AND (uiMode = UINT#40) AND fbGate.xCommandPulse THEN
    IF uiCmd = UINT#10 THEN GVL_IFOV.xAxisEnable := TRUE; GVL_IFOV.xMotionPermit := TRUE;
    ELSIF uiCmd = UINT#11 THEN GVL_IFOV.xStop := TRUE; GVL_IFOV.xAxisEnable := FALSE; GVL_IFOV.xMotionPermit := FALSE;
    ELSIF uiCmd = UINT#40 THEN
        IF NOT GVL_IFOV.xLoadAllowed THEN uiResult := UINT#400;
        ELSE GVL_IFOV.sJobFile := stRequest.sJobFile; GVL_IFOV.xLoad := TRUE; END_IF;
    ELSIF uiCmd = UINT#41 THEN
        IF NOT GVL_IFOV.xJobReady OR GVL_IFOV.xLoadBusy OR GVL_IFOV.xBusy THEN uiResult := UINT#401;
        ELSE GVL_IFOV.xValidate := TRUE; END_IF;
    ELSIF uiCmd = UINT#42 THEN
        GVL_IFOV.xLaserMode := (stRequest.uiFlags AND UINT#2) <> UINT#0;
        GVL_IFOV.xLaserPermit := (stRequest.uiFlags AND UINT#4) <> UINT#0;
        GVL_IFOV.uiPowerSet := stRequest.uiPower; GVL_IFOV.xStart := TRUE;
    ELSIF uiCmd = UINT#43 THEN GVL_IFOV.xReset := TRUE;
    END_IF;
END_IF;

// This core program is adapted only at its device arbitration boundaries.
MAIN_IFOV();
IF xCleanup AND NOT GVL_IFOV.xBusy AND NOT fbAxis.xActive THEN
    GVL_IFOV.xAxisEnable := FALSE; GVL_IFOV.xMotionPermit := FALSE;
    GVL_IFOV.xLaserMode := FALSE; GVL_IFOV.xLaserPermit := FALSE; xCleanup := FALSE;
END_IF;

IF GVL_IFOV_HMI.udiStatusGuard >= UDINT#4294967294 THEN GVL_IFOV_HMI.udiStatusGuard := UDINT#0; END_IF;
GVL_IFOV_HMI.udiStatusGuard := GVL_IFOV_HMI.udiStatusGuard + UDINT#1;
GVL_IFOV_HMI.stStatus.udiMagic := UDINT#16#534F5649;
GVL_IFOV_HMI.stStatus.uiVersion := UINT#1;
GVL_IFOV_HMI.stStatus.uiMode := fbGate.uiMode;
GVL_IFOV_HMI.stStatus.udiOwnerSession := fbGate.udiOwnerSession;
GVL_IFOV_HMI.stStatus.udiAckSession := fbGate.udiAckSession;
GVL_IFOV_HMI.stStatus.udiAckCommand := fbGate.udiAckCommand;
GVL_IFOV_HMI.stStatus.uiResult := uiResult;
GVL_IFOV_HMI.stStatus.uiGateReject := fbGate.uiReject;
GVL_IFOV_HMI.stStatus.udiFlags := UDINT#0;
IF fbGate.xPeerFresh THEN GVL_IFOV_HMI.stStatus.udiFlags := GVL_IFOV_HMI.stStatus.udiFlags OR UDINT#1; END_IF;
IF fbGate.xOwned THEN GVL_IFOV_HMI.stStatus.udiFlags := GVL_IFOV_HMI.stStatus.udiFlags OR UDINT#2; END_IF;
IF xAxisIo THEN GVL_IFOV_HMI.stStatus.udiFlags := GVL_IFOV_HMI.stStatus.udiFlags OR UDINT#4; END_IF;
IF fbGalvo.xQualified THEN GVL_IFOV_HMI.stStatus.udiFlags := GVL_IFOV_HMI.stStatus.udiFlags OR UDINT#8; END_IF;
IF xLaserIo THEN GVL_IFOV_HMI.stStatus.udiFlags := GVL_IFOV_HMI.stStatus.udiFlags OR UDINT#16; END_IF;
IF (GVL_IFOV_HMI.xAxisOverride AND fbAxis.xPowered) OR (NOT GVL_IFOV_HMI.xAxisOverride AND GVL_IFOV.xNcPowered) THEN
    GVL_IFOV_HMI.stStatus.udiFlags := GVL_IFOV_HMI.stStatus.udiFlags OR UDINT#32; END_IF;
IF NOT GVL_IFOV.Axis.Status.StandStill AND ((GVL_IFOV_HMI.stStatus.udiFlags AND UDINT#32) <> UDINT#0) THEN
    GVL_IFOV_HMI.stStatus.udiFlags := GVL_IFOV_HMI.stStatus.udiFlags OR UDINT#64; END_IF;
IF xGalvoEnable THEN GVL_IFOV_HMI.stStatus.udiFlags := GVL_IFOV_HMI.stStatus.udiFlags OR UDINT#128; END_IF;
IF GVL_IFOV.xLaserOffConfirmed THEN GVL_IFOV_HMI.stStatus.udiFlags := GVL_IFOV_HMI.stStatus.udiFlags OR UDINT#256; END_IF;
IF GVL_IFOV.uiLaserState = UINT#60 THEN GVL_IFOV_HMI.stStatus.udiFlags := GVL_IFOV_HMI.stStatus.udiFlags OR UDINT#512; END_IF;
IF GVL_IFOV.xCommandedLaser THEN GVL_IFOV_HMI.stStatus.udiFlags := GVL_IFOV_HMI.stStatus.udiFlags OR UDINT#1024; END_IF;
IF GVL_IFOV.xJobReady THEN GVL_IFOV_HMI.stStatus.udiFlags := GVL_IFOV_HMI.stStatus.udiFlags OR UDINT#2048; END_IF;
IF GVL_IFOV.xPreflightOk THEN GVL_IFOV_HMI.stStatus.udiFlags := GVL_IFOV_HMI.stStatus.udiFlags OR UDINT#4096; END_IF;
IF GVL_IFOV.xBusy THEN GVL_IFOV_HMI.stStatus.udiFlags := GVL_IFOV_HMI.stStatus.udiFlags OR UDINT#8192; END_IF;
IF GVL_IFOV.xDone THEN GVL_IFOV_HMI.stStatus.udiFlags := GVL_IFOV_HMI.stStatus.udiFlags OR UDINT#16384; END_IF;
IF fbGate.xLost THEN GVL_IFOV_HMI.stStatus.udiFlags := GVL_IFOV_HMI.stStatus.udiFlags OR UDINT#32768; END_IF;
IF udiScan = UDINT#4294967295 THEN udiScan := UDINT#0; ELSE udiScan := udiScan + UDINT#1; END_IF;
GVL_IFOV_HMI.stStatus.udiScan := udiScan;
GVL_IFOV_HMI.stStatus.uiCoordinatorState := GVL_IFOV.uiState;
GVL_IFOV_HMI.stStatus.uiCoordinatorFault := GVL_IFOV.uiFault;
GVL_IFOV_HMI.stStatus.uiLaserState := GVL_IFOV.uiLaserState;
GVL_IFOV_HMI.stStatus.uiLaserFault := GVL_IFOV.uiLaserFault;
GVL_IFOV_HMI.stStatus.udiNcError := GVL_IFOV.udiNcError;
IF GVL_IFOV_HMI.xAxisOverride THEN GVL_IFOV_HMI.stStatus.udiNcError := fbAxis.udiError; END_IF;
GVL_IFOV_HMI.stStatus.udiPointCount := GVL_IFOV.udiPointCount;
GVL_IFOV_HMI.stStatus.udiPointIndex := GVL_IFOV.udiCurrentPoint;
GVL_IFOV_HMI.stStatus.udiLoadError := GVL_IFOV.udiLoadError;
GVL_IFOV_HMI.stStatus.uiPreflightError := GVL_IFOV.uiPreflightError;
GVL_IFOV_HMI.stStatus.uiAxisEcState := GVL_IFOV.uiAxisEcState;
GVL_IFOV_HMI.stStatus.uiGalvoEcState := GVL_IFOV.uiGalvoEcState;
GVL_IFOV_HMI.stStatus.uiLaserEcState := GVL_IFOV.uiLaserEcState;
GVL_IFOV_HMI.stStatus.uiGalvoStatus := GVL_IFOV.iGalvoStatus;
GVL_IFOV_HMI.stStatus.uiGalvoAck := GVL_IFOV.iGalvoAck;
GVL_IFOV_HMI.stStatus.uiGalvoFrames := GVL_IFOV.iGalvoFrames;
GVL_IFOV_HMI.stStatus.uiLaserStatus := GVL_IFOV.iLaserStatus;
GVL_IFOV_HMI.stStatus.uiLaserAck := GVL_IFOV.iLaserAck;
GVL_IFOV_HMI.stStatus.uiLaserFrames := GVL_IFOV.iLaserFrames;
GVL_IFOV_HMI.stStatus.lrAxisPos := GVL_IFOV.Axis.NcToPlc.ActPos;
GVL_IFOV_HMI.stStatus.lrAxisVel := GVL_IFOV.Axis.NcToPlc.ActVelo;
GVL_IFOV_HMI.stStatus.lrGalvoX := lrX; GVL_IFOV_HMI.stStatus.lrGalvoY := lrY;
GVL_IFOV_HMI.stStatus.lrAxisMin := GVL_IFOV.stConfig.lrAxisMin;
GVL_IFOV_HMI.stStatus.lrAxisMax := GVL_IFOV.stConfig.lrAxisMax;
GVL_IFOV_HMI.stStatus.lrAxisVmax := GVL_IFOV.stConfig.lrAxisVmax;
GVL_IFOV_HMI.stStatus.uiPower := uiPower;
GVL_IFOV_HMI.stStatus.uiPulseRemainingMs := UINT#0;
GVL_IFOV_HMI.stStatus.uiPulseRemainingMs := ULINT_TO_UINT(fbPulse.ulRemaining100ns / ULINT#10000);
GVL_IFOV_HMI.stStatus.udiLaserPointCount := GVL_IFOV.udiLaserPointCount;
GVL_IFOV_HMI.stStatus.udiCapabilities := UDINT#0;
IF GVL_IFOV_HMI.xAxisDebugCommissioned THEN GVL_IFOV_HMI.stStatus.udiCapabilities := GVL_IFOV_HMI.stStatus.udiCapabilities OR UDINT#1; END_IF;
IF GVL_IFOV_HMI.xGalvoDebugCommissioned THEN GVL_IFOV_HMI.stStatus.udiCapabilities := GVL_IFOV_HMI.stStatus.udiCapabilities OR UDINT#2; END_IF;
IF GVL_IFOV_HMI.xLaserDebugCommissioned THEN GVL_IFOV_HMI.stStatus.udiCapabilities := GVL_IFOV_HMI.stStatus.udiCapabilities OR UDINT#4; END_IF;
IF GVL_IFOV.xLaserHeartbeatProtectionVerified AND GVL_IFOV.xLaserTimingVerified AND GVL_IFOV.xLaserInterlockLinked THEN
    GVL_IFOV_HMI.stStatus.udiCapabilities := GVL_IFOV_HMI.stStatus.udiCapabilities OR UDINT#8; END_IF;
GVL_IFOV_HMI.udiStatusGuard := GVL_IFOV_HMI.udiStatusGuard + UDINT#1;
xWasOwned := fbGate.xOwned;
END_PROGRAM
