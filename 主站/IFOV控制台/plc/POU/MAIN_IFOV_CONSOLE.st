PROGRAM MAIN_IFOV_CONSOLE
VAR
    fbGate : FB_IFOV_HmiGate;
    fbAxis : FB_IFOV_ManualAxis;
    fbPulse : FB_IFOV_TestPulse;
    fbGalvo : FB_IFOV_GalvoLink;
    fbWorkspace : FB_IFOV_Workspace;
    stRequest, rCandidate : ST_IFOV_HmiRequest;
    udiGuard, udiScan : UDINT;
    xSnapshot, xAxisIo, xGalvoIo, xLaserIo, xGalvoCfg, xTargetValid : BOOL;
    xGalvoEnable, xLaserPrepare, xLaserReset, xWasOwned, xSuppress, xCleanup, xPulseStart : BOOL;
    udiLaserInhibit : UDINT;
    uiMode, uiCmd, uiResult, uiPower : UINT;
    lrX, lrY, lrCodeX, lrCodeY : LREAL;
    lrMachineX, lrMachineY, lrGalvoMinX, lrGalvoMaxX, lrGalvoMinY, lrGalvoMaxY, lrBoundA, lrBoundB : LREAL;
    lrAxisTarget, lrCandidateX, lrCandidateY : LREAL;
    lrOriginScaleX, lrOriginScaleY, lrOriginZeroX, lrOriginZeroY, lrOriginLimit : LREAL;
    xCanEdit, xCaptureReady, xReferenceLost, xSettled, xAxisCommand, xAreaOk : BOOL;
    xDirectionReferenceLost : BOOL;
    uiAxisCommand : UINT;
    lrReachXMin, lrReachXMax, lrReachYMin, lrReachYMax, lrStepDirection : LREAL;
    ulTargetWritten : ULINT;
    ulNow : ULINT;
END_VAR
// IMPLEMENTATION_START
ulNow := F_GetActualDcTime64() / ULINT#100;
GVL_IFOV.Axis.ReadStatus();
udiGuard := GVL_IFOV_HMI.udiRequestGuard;
rCandidate := GVL_IFOV_HMI.stRequest;
xSnapshot := (udiGuard <> UDINT#0) AND ((udiGuard MOD UDINT#2) = UDINT#0)
    AND (udiGuard = GVL_IFOV_HMI.udiRequestGuard)
    AND (rCandidate.udiMagic = UDINT#16#514F5649) AND (rCandidate.uiVersion = UINT#3)
    AND F_IFOV_HmiNumberOk(rCandidate.lrPosition) AND F_IFOV_HmiNumberOk(rCandidate.lrVelocity)
    AND F_IFOV_HmiNumberOk(rCandidate.lrStep) AND F_IFOV_HmiNumberOk(rCandidate.lrGalvoX) AND F_IFOV_HmiNumberOk(rCandidate.lrGalvoY)
    AND F_IFOV_HmiNumberOk(rCandidate.lrWorkXMin) AND F_IFOV_HmiNumberOk(rCandidate.lrWorkYMin)
    AND F_IFOV_HmiNumberOk(rCandidate.lrWorkXMax) AND F_IFOV_HmiNumberOk(rCandidate.lrWorkYMax)
    AND (rCandidate.uiCoordinateFrame <= UINT#1)
    AND ((rCandidate.iAxisDirection = INT#1) OR (rCandidate.iAxisDirection = -INT#1))
    AND ((rCandidate.iGalvoDirectionX = INT#1) OR (rCandidate.iGalvoDirectionX = -INT#1))
    AND ((rCandidate.iGalvoDirectionY = INT#1) OR (rCandidate.iGalvoDirectionY = -INT#1))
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
xGalvoCfg := GVL_IFOV_HMI.xGalvoDebugCommissioned AND GVL_IFOV.stConfig.xGalvoCalibrationVerified
    AND F_IFOV_HmiNumberOk(GVL_IFOV.stConfig.lrGalvoScaleX) AND F_IFOV_HmiNumberOk(GVL_IFOV.stConfig.lrGalvoScaleY)
    AND F_IFOV_HmiNumberOk(GVL_IFOV.stConfig.lrGalvoZeroX) AND F_IFOV_HmiNumberOk(GVL_IFOV.stConfig.lrGalvoZeroY)
    AND F_IFOV_HmiNumberOk(GVL_IFOV.stConfig.lrGalvoLimit);
IF xGalvoCfg THEN
    xGalvoCfg := (ABS(GVL_IFOV.stConfig.lrGalvoScaleX) > LREAL#0.0)
        AND (ABS(GVL_IFOV.stConfig.lrGalvoScaleY) > LREAL#0.0)
        AND (GVL_IFOV.stConfig.lrGalvoLimit > LREAL#0.0) AND (GVL_IFOV.stConfig.lrGalvoLimit <= LREAL#32767.0);
END_IF;
lrMachineX := LREAL#0.0; lrMachineY := LREAL#0.0;
lrGalvoMinX := LREAL#0.0; lrGalvoMaxX := LREAL#0.0; lrGalvoMinY := LREAL#0.0; lrGalvoMaxY := LREAL#0.0;
IF xGalvoCfg THEN
    lrMachineX := (INT_TO_LREAL(GVL_IFOV.qGalvoX) - GVL_IFOV.stConfig.lrGalvoZeroX) / GVL_IFOV.stConfig.lrGalvoScaleX;
    lrMachineY := (INT_TO_LREAL(GVL_IFOV.qGalvoY) - GVL_IFOV.stConfig.lrGalvoZeroY) / GVL_IFOV.stConfig.lrGalvoScaleY;
    lrBoundA := (-GVL_IFOV.stConfig.lrGalvoLimit - GVL_IFOV.stConfig.lrGalvoZeroX) / GVL_IFOV.stConfig.lrGalvoScaleX;
    lrBoundB := (GVL_IFOV.stConfig.lrGalvoLimit - GVL_IFOV.stConfig.lrGalvoZeroX) / GVL_IFOV.stConfig.lrGalvoScaleX;
    lrGalvoMinX := MIN(lrBoundA, lrBoundB); lrGalvoMaxX := MAX(lrBoundA, lrBoundB);
    lrBoundA := (-GVL_IFOV.stConfig.lrGalvoLimit - GVL_IFOV.stConfig.lrGalvoZeroY) / GVL_IFOV.stConfig.lrGalvoScaleY;
    lrBoundB := (GVL_IFOV.stConfig.lrGalvoLimit - GVL_IFOV.stConfig.lrGalvoZeroY) / GVL_IFOV.stConfig.lrGalvoScaleY;
    lrGalvoMinY := MIN(lrBoundA, lrBoundB); lrGalvoMaxY := MAX(lrBoundA, lrBoundB);
END_IF;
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
xLaserReset := FALSE; xPulseStart := FALSE;
IF fbGate.xCommandPulse AND (uiCmd = UINT#1) THEN
    xGalvoEnable := FALSE; xLaserPrepare := FALSE; xTargetValid := FALSE;
    uiPower := UINT#0;
END_IF;

xSettled := xTargetValid AND (ulNow >= ulTargetWritten) AND ((ulNow - ulTargetWritten) >= ULINT#500000);
xCanEdit := GVL_IFOV.Axis.Status.StandStill AND NOT fbAxis.xBusy
    AND NOT GVL_IFOV.xBusy AND NOT GVL_IFOV.xLoadBusy AND NOT GVL_IFOV.xPreflightBusy
    AND NOT GVL_IFOV.Axis.Status.ExtSetPointGenEnabled AND NOT xLaserPrepare AND NOT fbPulse.xRequest
    AND ((GVL_IFOV.qLaserFlags AND UINT#16#0300) = UINT#0) AND ((GVL_IFOV.iLaserStatus AND UINT#16#0010) = UINT#0);
xCaptureReady := xCanEdit AND xAxisIo AND GVL_IFOV.stConfig.xNcScalingVerified
    AND NOT GVL_IFOV.Axis.Status.Error AND xGalvoIo AND xGalvoCfg AND fbGalvo.xQualified
    AND xGalvoEnable AND xSettled AND fbWorkspace.xDirectionsVerified;
xReferenceLost := NOT xAxisIo OR NOT GVL_IFOV.stConfig.xNcScalingVerified OR GVL_IFOV.Axis.Status.Error
    OR NOT xGalvoIo OR NOT xGalvoCfg;
xDirectionReferenceLost := FALSE;
IF fbWorkspace.xOriginValid OR fbWorkspace.xDirectionsVerified THEN
    xDirectionReferenceLost := (lrOriginScaleX <> GVL_IFOV.stConfig.lrGalvoScaleX)
        OR (lrOriginScaleY <> GVL_IFOV.stConfig.lrGalvoScaleY) OR (lrOriginZeroX <> GVL_IFOV.stConfig.lrGalvoZeroX)
        OR (lrOriginZeroY <> GVL_IFOV.stConfig.lrGalvoZeroY) OR (lrOriginLimit <> GVL_IFOV.stConfig.lrGalvoLimit);
END_IF;
xReferenceLost := xReferenceLost OR xDirectionReferenceLost;
lrReachXMin := GVL_IFOV.stConfig.lrAxisMin; lrReachXMax := GVL_IFOV.stConfig.lrAxisMax;
IF fbWorkspace.iAxisDirection = -INT#1 THEN lrReachXMin := -GVL_IFOV.stConfig.lrAxisMax; lrReachXMax := -GVL_IFOV.stConfig.lrAxisMin; END_IF;
IF fbWorkspace.iGalvoDirectionX = -INT#1 THEN lrReachXMin := lrReachXMin - lrGalvoMaxX; lrReachXMax := lrReachXMax - lrGalvoMinX;
ELSE lrReachXMin := lrReachXMin + lrGalvoMinX; lrReachXMax := lrReachXMax + lrGalvoMaxX; END_IF;
lrReachYMin := lrGalvoMinY; lrReachYMax := lrGalvoMaxY;
IF fbWorkspace.iGalvoDirectionY = -INT#1 THEN lrReachYMin := -lrGalvoMaxY; lrReachYMax := -lrGalvoMinY; END_IF;
fbWorkspace(xCommand := fbGate.xOwned AND (uiMode = UINT#50) AND fbGate.xCommandPulse
        AND (uiCmd >= UINT#50) AND (uiCmd <= UINT#53), uiCommand := uiCmd,
    xCanEdit := xCanEdit, xReadyToCapture := xCaptureReady, xReferenceLost := xReferenceLost,
    xDirectionReferenceLost := xDirectionReferenceLost,
    iRequestedAxisDirection := stRequest.iAxisDirection, iRequestedGalvoDirectionX := stRequest.iGalvoDirectionX,
    iRequestedGalvoDirectionY := stRequest.iGalvoDirectionY,
    lrAxisActual := GVL_IFOV.Axis.NcToPlc.ActPos, lrGalvoActualX := lrMachineX, lrGalvoActualY := lrMachineY,
    lrReachXMin := lrReachXMin, lrReachXMax := lrReachXMax, lrReachYMin := lrReachYMin, lrReachYMax := lrReachYMax,
    lrRequestedXMin := stRequest.lrWorkXMin, lrRequestedYMin := stRequest.lrWorkYMin,
    lrRequestedXMax := stRequest.lrWorkXMax, lrRequestedYMax := stRequest.lrWorkYMax);
IF fbGate.xCommandPulse AND (uiMode = UINT#50) AND (uiCmd >= UINT#50) THEN
    uiResult := fbWorkspace.uiResult;
    IF ((uiCmd = UINT#50) OR (uiCmd = UINT#53)) AND (uiResult = UINT#0) THEN
        lrOriginScaleX := GVL_IFOV.stConfig.lrGalvoScaleX; lrOriginScaleY := GVL_IFOV.stConfig.lrGalvoScaleY;
        lrOriginZeroX := GVL_IFOV.stConfig.lrGalvoZeroX; lrOriginZeroY := GVL_IFOV.stConfig.lrGalvoZeroY;
        lrOriginLimit := GVL_IFOV.stConfig.lrGalvoLimit;
    END_IF;
END_IF;
GVL_IFOV.stConfig.xWorkOriginValid := fbWorkspace.xOriginValid; GVL_IFOV.stConfig.xWorkFieldValid := fbWorkspace.xFieldValid;
GVL_IFOV.stConfig.udiWorkRevision := fbWorkspace.udiRevision; GVL_IFOV.stConfig.lrAxisBase := fbWorkspace.lrAxisOrigin;
GVL_IFOV.stConfig.lrGalvoBaseX := fbWorkspace.lrGalvoOriginX; GVL_IFOV.stConfig.lrGalvoBaseY := fbWorkspace.lrGalvoOriginY;
GVL_IFOV.stConfig.lrWorkXMin := fbWorkspace.lrXMin; GVL_IFOV.stConfig.lrWorkYMin := fbWorkspace.lrYMin;
GVL_IFOV.stConfig.lrWorkXMax := fbWorkspace.lrXMax; GVL_IFOV.stConfig.lrWorkYMax := fbWorkspace.lrYMax;
GVL_IFOV.stConfig.iWorkAxisDirection := fbWorkspace.iAxisDirection;
GVL_IFOV.stConfig.iWorkGalvoDirectionX := fbWorkspace.iGalvoDirectionX;
GVL_IFOV.stConfig.iWorkGalvoDirectionY := fbWorkspace.iGalvoDirectionY;

GVL_IFOV_HMI.xAxisOverride := (fbGate.xOwned AND ((uiMode = UINT#10) OR (uiMode = UINT#50))) OR fbAxis.xActive;
xAxisCommand := fbGate.xCommandPulse AND ((uiMode = UINT#10) OR (uiMode = UINT#50)) AND (uiCmd >= UINT#10) AND (uiCmd <= UINT#15);
lrAxisTarget := stRequest.lrPosition;
uiAxisCommand := uiCmd;
IF xAxisCommand AND (uiCmd >= UINT#13) THEN
    IF (stRequest.uiCoordinateFrame = UINT#1) AND NOT fbWorkspace.xOriginValid THEN
        xAxisCommand := FALSE; uiResult := UINT#502;
    ELSE
        lrStepDirection := LREAL#1.0;
        IF stRequest.uiCoordinateFrame = UINT#1 THEN
            lrStepDirection := INT_TO_LREAL(fbWorkspace.iAxisDirection);
            IF uiCmd = UINT#13 THEN lrAxisTarget := fbWorkspace.lrAxisOrigin + lrAxisTarget * lrStepDirection; END_IF;
            IF fbWorkspace.iAxisDirection = -INT#1 THEN
                IF uiCmd = UINT#14 THEN uiAxisCommand := UINT#15; END_IF;
                IF uiCmd = UINT#15 THEN uiAxisCommand := UINT#14; END_IF;
            END_IF;
        END_IF;
        lrCandidateX := lrAxisTarget;
        IF uiCmd = UINT#14 THEN lrCandidateX := GVL_IFOV.Axis.NcToPlc.ActPos + lrStepDirection * stRequest.lrStep; END_IF;
        IF uiCmd = UINT#15 THEN lrCandidateX := GVL_IFOV.Axis.NcToPlc.ActPos - lrStepDirection * stRequest.lrStep; END_IF;
        IF (uiMode = UINT#50) AND xTargetValid AND NOT xSettled THEN xAxisCommand := FALSE; uiResult := UINT#508;
        ELSIF fbWorkspace.xFieldValid AND NOT F_IFOV_WorkPointInside(
            lrX := INT_TO_LREAL(fbWorkspace.iAxisDirection) * (lrCandidateX - fbWorkspace.lrAxisOrigin) + INT_TO_LREAL(fbWorkspace.iGalvoDirectionX) * (lrMachineX - fbWorkspace.lrGalvoOriginX),
            lrY := INT_TO_LREAL(fbWorkspace.iGalvoDirectionY) * (lrMachineY - fbWorkspace.lrGalvoOriginY),
            lrXMin := fbWorkspace.lrXMin, lrYMin := fbWorkspace.lrYMin, lrXMax := fbWorkspace.lrXMax, lrYMax := fbWorkspace.lrYMax) THEN
            xAxisCommand := FALSE; uiResult := UINT#506;
        END_IF;
    END_IF;
END_IF;
IF GVL_IFOV_HMI.xAxisOverride THEN
    fbAxis(Axis := GVL_IFOV.Axis, xOwner := fbGate.xOwned AND ((uiMode = UINT#10) OR (uiMode = UINT#50)),
        xIoValid := xAxisIo, xCommissioned := GVL_IFOV_HMI.xAxisDebugCommissioned,
        xCommand := xAxisCommand, uiCommand := uiAxisCommand,
        xStop := fbGate.xStop OR (fbWorkspace.xChanged AND NOT fbWorkspace.xOriginValid), lrPosition := lrAxisTarget, lrVelocity := stRequest.lrVelocity,
        lrStep := stRequest.lrStep, stCfg := GVL_IFOV.stConfig);
    IF xAxisCommand THEN uiResult := fbAxis.uiResult; END_IF;
END_IF;

IF fbGate.xOwned AND ((uiMode = UINT#20) OR (uiMode = UINT#50)) AND fbGate.xCommandPulse THEN
    IF uiCmd = UINT#22 THEN xGalvoEnable := FALSE;
    ELSIF (uiCmd = UINT#20) OR (uiCmd = UINT#21) THEN
        IF NOT xGalvoIo OR NOT xGalvoCfg OR NOT fbGalvo.xQualified THEN uiResult := UINT#200;
        ELSIF uiCmd = UINT#20 THEN
            lrCandidateX := stRequest.lrGalvoX; lrCandidateY := stRequest.lrGalvoY;
            IF stRequest.uiCoordinateFrame = UINT#1 THEN
                lrCandidateX := INT_TO_LREAL(fbWorkspace.iGalvoDirectionX) * lrCandidateX + fbWorkspace.lrGalvoOriginX;
                lrCandidateY := INT_TO_LREAL(fbWorkspace.iGalvoDirectionY) * lrCandidateY + fbWorkspace.lrGalvoOriginY;
            END_IF;
            lrCodeX := lrCandidateX * GVL_IFOV.stConfig.lrGalvoScaleX + GVL_IFOV.stConfig.lrGalvoZeroX;
            lrCodeY := lrCandidateY * GVL_IFOV.stConfig.lrGalvoScaleY + GVL_IFOV.stConfig.lrGalvoZeroY;
            xAreaOk := TRUE;
            IF fbWorkspace.xFieldValid THEN
                xAreaOk := F_IFOV_WorkPointInside(lrX := INT_TO_LREAL(fbWorkspace.iAxisDirection) * (GVL_IFOV.Axis.NcToPlc.ActPos - fbWorkspace.lrAxisOrigin) + INT_TO_LREAL(fbWorkspace.iGalvoDirectionX) * (lrCandidateX - fbWorkspace.lrGalvoOriginX),
                    lrY := INT_TO_LREAL(fbWorkspace.iGalvoDirectionY) * (lrCandidateY - fbWorkspace.lrGalvoOriginY), lrXMin := fbWorkspace.lrXMin, lrYMin := fbWorkspace.lrYMin,
                    lrXMax := fbWorkspace.lrXMax, lrYMax := fbWorkspace.lrYMax);
            END_IF;
            IF (stRequest.uiCoordinateFrame = UINT#1) AND NOT fbWorkspace.xOriginValid THEN uiResult := UINT#502;
            ELSIF (uiMode = UINT#50) AND (fbAxis.xBusy OR NOT GVL_IFOV.Axis.Status.StandStill) THEN uiResult := UINT#508;
            ELSIF NOT xAreaOk THEN uiResult := UINT#506;
            ELSIF (ABS(lrCodeX) > GVL_IFOV.stConfig.lrGalvoLimit) OR (ABS(lrCodeY) > GVL_IFOV.stConfig.lrGalvoLimit) THEN uiResult := UINT#201;
            ELSE
                lrX := lrCandidateX; lrY := lrCandidateY; xTargetValid := TRUE; ulTargetWritten := ulNow;
                GVL_IFOV_HMI.iManualGalvoX := LREAL_TO_INT(lrCodeX); GVL_IFOV_HMI.iManualGalvoY := LREAL_TO_INT(lrCodeY);
            END_IF;
        ELSIF NOT xTargetValid THEN uiResult := UINT#202;
        ELSIF (uiMode = UINT#50) AND (fbAxis.xBusy OR NOT GVL_IFOV.Axis.Status.StandStill) THEN uiResult := UINT#508;
        ELSE xGalvoEnable := TRUE; ulTargetWritten := ulNow;
        END_IF;
    END_IF;
END_IF;
IF NOT fbGate.xOwned OR ((uiMode <> UINT#20) AND (uiMode <> UINT#50)) OR NOT xGalvoIo OR NOT xGalvoCfg OR fbGalvo.xFault OR fbGate.xStop THEN xGalvoEnable := FALSE; END_IF;
GVL_IFOV_HMI.xManualGalvoActive := fbGate.xOwned AND ((uiMode = UINT#20) OR (uiMode = UINT#50));
GVL_IFOV_HMI.xManualGalvoEnable := xGalvoEnable;
GVL_IFOV_HMI.lrManualGalvoX := lrX; GVL_IFOV_HMI.lrManualGalvoY := lrY;

IF fbGate.xOwned AND (uiMode = UINT#30) AND fbGate.xCommandPulse THEN
    IF uiCmd = UINT#30 THEN xLaserReset := TRUE; xLaserPrepare := FALSE;
    ELSIF uiCmd = UINT#32 THEN xLaserPrepare := FALSE;
    ELSIF uiCmd = UINT#31 THEN
        IF NOT xLaserIo OR NOT GVL_IFOV.xLaserInterlockLinked OR NOT GVL_IFOV.xLaserHardwarePermit
            OR NOT GVL_IFOV.xLaserTimingVerified OR NOT GVL_IFOV.xLaserHeartbeatProtectionVerified THEN uiResult := UINT#300;
        ELSIF (stRequest.uiPower = UINT#1) OR (stRequest.uiPower > UINT#1000) THEN uiResult := UINT#301;
        ELSIF NOT GVL_IFOV.xLaserOffConfirmed OR xLaserPrepare THEN uiResult := UINT#302;
        ELSE uiPower := stRequest.uiPower; xLaserPrepare := TRUE; END_IF;
    ELSIF (uiCmd = UINT#33) OR (uiCmd = UINT#34) THEN
        IF NOT xLaserIo OR NOT GVL_IFOV.xLaserInterlockLinked OR NOT GVL_IFOV.xLaserHardwarePermit
            OR NOT GVL_IFOV.xLaserTimingVerified OR NOT GVL_IFOV.xLaserHeartbeatProtectionVerified THEN uiResult := UINT#300;
        ELSIF NOT xLaserPrepare OR (GVL_IFOV.uiLaserState <> UINT#60) THEN uiResult := UINT#303;
        ELSIF (stRequest.uiPower = UINT#1) OR (stRequest.uiPower > UINT#1000)
            OR ((uiCmd = UINT#33) AND (stRequest.uiPower = UINT#0)) THEN uiResult := UINT#301;
        ELSIF (uiCmd = UINT#33) AND fbPulse.xRequest THEN uiResult := UINT#304;
        ELSIF (uiCmd = UINT#33) AND ((stRequest.udiLaserOnMs < UDINT#10) OR (stRequest.udiLaserOnMs > UDINT#60000)) THEN uiResult := UINT#305;
        ELSE
            uiPower := stRequest.uiPower;
            IF uiCmd = UINT#33 THEN xPulseStart := TRUE; END_IF;
        END_IF;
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
    xStart := xPulseStart, udiDurationMs := stRequest.udiLaserOnMs,
    xStop := fbGate.xStop, ulNow100ns := ulNow);
GVL_IFOV_HMI.xManualLaserRequest := fbPulse.xRequest AND (uiPower >= UINT#2);

IF fbGate.xOwned AND (uiMode = UINT#40) AND fbGate.xCommandPulse THEN
    IF uiCmd = UINT#10 THEN GVL_IFOV.xAxisEnable := TRUE; GVL_IFOV.xMotionPermit := TRUE;
    ELSIF uiCmd = UINT#11 THEN GVL_IFOV.xStop := TRUE; GVL_IFOV.xAxisEnable := FALSE; GVL_IFOV.xMotionPermit := FALSE;
    ELSIF uiCmd = UINT#40 THEN
        IF NOT GVL_IFOV.xLoadAllowed THEN uiResult := UINT#400;
        ELSE GVL_IFOV.sJobFile := stRequest.sJobFile; GVL_IFOV.xLoad := TRUE; END_IF;
    ELSIF uiCmd = UINT#41 THEN
        IF NOT fbWorkspace.xOriginValid OR NOT fbWorkspace.xFieldValid THEN uiResult := UINT#507;
        ELSIF NOT GVL_IFOV.xJobReady OR GVL_IFOV.xLoadBusy OR GVL_IFOV.xBusy THEN uiResult := UINT#401;
        ELSE GVL_IFOV.xValidate := TRUE; END_IF;
    ELSIF uiCmd = UINT#42 THEN
        IF NOT fbWorkspace.xOriginValid OR NOT fbWorkspace.xFieldValid THEN uiResult := UINT#507;
        ELSIF NOT GVL_IFOV.xPreflightOk THEN uiResult := UINT#401;
        ELSE
        GVL_IFOV.xLaserMode := (stRequest.uiFlags AND UINT#2) <> UINT#0;
        GVL_IFOV.xLaserPermit := (stRequest.uiFlags AND UINT#4) <> UINT#0;
        GVL_IFOV.uiPowerSet := stRequest.uiPower; GVL_IFOV.xStart := TRUE;
        END_IF;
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
GVL_IFOV_HMI.stStatus.uiVersion := UINT#3;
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
// Report the quantized command actually in the process image, including jobs.
IF xGalvoCfg THEN
    lrMachineX := (INT_TO_LREAL(GVL_IFOV.qGalvoX) - GVL_IFOV.stConfig.lrGalvoZeroX) / GVL_IFOV.stConfig.lrGalvoScaleX;
    lrMachineY := (INT_TO_LREAL(GVL_IFOV.qGalvoY) - GVL_IFOV.stConfig.lrGalvoZeroY) / GVL_IFOV.stConfig.lrGalvoScaleY;
END_IF;
GVL_IFOV_HMI.stStatus.lrGalvoX := lrMachineX; GVL_IFOV_HMI.stStatus.lrGalvoY := lrMachineY;
GVL_IFOV_HMI.stStatus.udiWorkspaceFlags := UDINT#0;
IF fbWorkspace.xOriginValid THEN GVL_IFOV_HMI.stStatus.udiWorkspaceFlags := GVL_IFOV_HMI.stStatus.udiWorkspaceFlags OR UDINT#1; END_IF;
IF fbWorkspace.xFieldValid THEN GVL_IFOV_HMI.stStatus.udiWorkspaceFlags := GVL_IFOV_HMI.stStatus.udiWorkspaceFlags OR UDINT#2; END_IF;
IF xCaptureReady THEN GVL_IFOV_HMI.stStatus.udiWorkspaceFlags := GVL_IFOV_HMI.stStatus.udiWorkspaceFlags OR UDINT#4; END_IF;
IF xCanEdit THEN GVL_IFOV_HMI.stStatus.udiWorkspaceFlags := GVL_IFOV_HMI.stStatus.udiWorkspaceFlags OR UDINT#8; END_IF;
IF xSettled THEN GVL_IFOV_HMI.stStatus.udiWorkspaceFlags := GVL_IFOV_HMI.stStatus.udiWorkspaceFlags OR UDINT#32; END_IF;
IF fbWorkspace.xDirectionsVerified THEN GVL_IFOV_HMI.stStatus.udiWorkspaceFlags := GVL_IFOV_HMI.stStatus.udiWorkspaceFlags OR UDINT#64; END_IF;
GVL_IFOV_HMI.stStatus.iAxisDirection := fbWorkspace.iAxisDirection;
GVL_IFOV_HMI.stStatus.iGalvoDirectionX := fbWorkspace.iGalvoDirectionX;
GVL_IFOV_HMI.stStatus.iGalvoDirectionY := fbWorkspace.iGalvoDirectionY;
GVL_IFOV_HMI.stStatus.udiWorkspaceRevision := fbWorkspace.udiRevision;
GVL_IFOV_HMI.stStatus.lrAxisOrigin := fbWorkspace.lrAxisOrigin;
GVL_IFOV_HMI.stStatus.lrGalvoOriginX := fbWorkspace.lrGalvoOriginX;
GVL_IFOV_HMI.stStatus.lrGalvoOriginY := fbWorkspace.lrGalvoOriginY;
GVL_IFOV_HMI.stStatus.lrWorkXMin := fbWorkspace.lrXMin; GVL_IFOV_HMI.stStatus.lrWorkYMin := fbWorkspace.lrYMin;
GVL_IFOV_HMI.stStatus.lrWorkXMax := fbWorkspace.lrXMax; GVL_IFOV_HMI.stStatus.lrWorkYMax := fbWorkspace.lrYMax;
GVL_IFOV_HMI.stStatus.lrWorkX := INT_TO_LREAL(fbWorkspace.iAxisDirection) * (GVL_IFOV.Axis.NcToPlc.ActPos - fbWorkspace.lrAxisOrigin) + INT_TO_LREAL(fbWorkspace.iGalvoDirectionX) * (lrMachineX - fbWorkspace.lrGalvoOriginX);
GVL_IFOV_HMI.stStatus.lrWorkY := INT_TO_LREAL(fbWorkspace.iGalvoDirectionY) * (lrMachineY - fbWorkspace.lrGalvoOriginY);
GVL_IFOV_HMI.stStatus.lrGalvoMinX := lrGalvoMinX; GVL_IFOV_HMI.stStatus.lrGalvoMaxX := lrGalvoMaxX;
GVL_IFOV_HMI.stStatus.lrGalvoMinY := lrGalvoMinY; GVL_IFOV_HMI.stStatus.lrGalvoMaxY := lrGalvoMaxY;
IF fbWorkspace.xFieldValid AND F_IFOV_WorkPointInside(lrX := GVL_IFOV_HMI.stStatus.lrWorkX, lrY := GVL_IFOV_HMI.stStatus.lrWorkY,
    lrXMin := fbWorkspace.lrXMin, lrYMin := fbWorkspace.lrYMin, lrXMax := fbWorkspace.lrXMax, lrYMax := fbWorkspace.lrYMax) THEN
    GVL_IFOV_HMI.stStatus.udiWorkspaceFlags := GVL_IFOV_HMI.stStatus.udiWorkspaceFlags OR UDINT#16;
END_IF;
GVL_IFOV_HMI.stStatus.lrAxisMin := GVL_IFOV.stConfig.lrAxisMin;
GVL_IFOV_HMI.stStatus.lrAxisMax := GVL_IFOV.stConfig.lrAxisMax;
GVL_IFOV_HMI.stStatus.lrAxisVmax := GVL_IFOV.stConfig.lrAxisVmax;
GVL_IFOV_HMI.stStatus.uiPower := uiPower;
GVL_IFOV_HMI.stStatus.uiPulseRemainingMs := UINT#0;
GVL_IFOV_HMI.stStatus.uiPulseRemainingMs := ULINT_TO_UINT(fbPulse.ulRemaining100ns / ULINT#10000);
GVL_IFOV_HMI.stStatus.uiPulseState := fbPulse.uiState;
GVL_IFOV_HMI.stStatus.uiPulseDurationMs := fbPulse.uiDurationMs;
IF fbPulse.xRequest THEN GVL_IFOV_HMI.stStatus.udiFlags := GVL_IFOV_HMI.stStatus.udiFlags OR UDINT#65536; END_IF;
udiLaserInhibit := UDINT#0;
IF NOT GVL_IFOV_HMI.xLaserDebugCommissioned THEN udiLaserInhibit := udiLaserInhibit OR UDINT#1; END_IF;
IF GVL_IFOV.wMasterDevState <> WORD#0 THEN udiLaserInhibit := udiLaserInhibit OR UDINT#2; END_IF;
IF GVL_IFOV.uiLaserEcState <> UINT#8 THEN udiLaserInhibit := udiLaserInhibit OR UDINT#4; END_IF;
IF GVL_IFOV.xLaserWcInvalid THEN udiLaserInhibit := udiLaserInhibit OR UDINT#8; END_IF;
IF NOT GVL_IFOV.xLaserInterlockLinked THEN udiLaserInhibit := udiLaserInhibit OR UDINT#16; END_IF;
IF NOT GVL_IFOV.xLaserHardwarePermit THEN udiLaserInhibit := udiLaserInhibit OR UDINT#32; END_IF;
IF NOT GVL_IFOV.xLaserTimingVerified THEN udiLaserInhibit := udiLaserInhibit OR UDINT#64; END_IF;
IF NOT GVL_IFOV.xLaserHeartbeatProtectionVerified THEN udiLaserInhibit := udiLaserInhibit OR UDINT#128; END_IF;
IF (GVL_IFOV.uiLaserFault <> UINT#0) OR ((GVL_IFOV.iLaserStatus AND UINT#16#0300) <> UINT#0) THEN
    udiLaserInhibit := udiLaserInhibit OR UDINT#256;
END_IF;
GVL_IFOV_HMI.stStatus.udiLaserInhibit := udiLaserInhibit;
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
