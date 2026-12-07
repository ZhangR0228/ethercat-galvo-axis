PROGRAM MAIN_IFOV
VAR
    fbLoader : FB_IFOV_FileLoader;
    fbPreflight : FB_IFOV_Preflight;
    fbCoordinator : FB_IFOV_Coordinator;
    fbPlayer : FB_IFOV_Player;
    fbLaser : FB_IFOV_LaserStream;
    fbGalvo : FB_IFOV_GalvoLink;
    fbNc : FB_IFOV_NcAdapter;
    stCandidate, stCommand : ST_IFOV_Point;
    xBus, xCanWrite, xValidated, xPointOk, xFollowing, xLaserPermit : BOOL;
    xValidatePrev, xValidateEdge, xConfigGate : BOOL;
    udiCandidate, udiLast : UDINT;
    ulNow : ULINT;
    xLaserIoHmi, xPrepareHmi, xMarkHmi : BOOL;
    uiPowerHmi, uiSegmentHmi : UINT;
    uiPreviousState, uiActivePower : UINT;
    lrFirst, lrFinal, lrCodeX, lrCodeY, lrPos, lrVel, lrAcc : LREAL;
END_VAR
// IMPLEMENTATION_START
// Call exactly once in a 1 ms task synchronized with NC SAF and EtherCAT I/O.
// Libraries: Tc2_Standard, Tc2_System, Tc2_EtherCAT, Tc2_MC2.
ulNow := F_GetActualDcTime64() / ULINT#100;
GVL_IFOV.Axis.ReadStatus();
xBus := GVL_IFOV.xDiagnosticsLinked AND GVL_IFOV.xProtocol8Verified
    AND (GVL_IFOV.wMasterDevState = WORD#0)
    AND NOT GVL_IFOV.xGalvoWcInvalid AND NOT GVL_IFOV.xLaserWcInvalid AND NOT GVL_IFOV.xAxisWcInvalid
    AND (GVL_IFOV.uiGalvoEcState = UINT#8) AND (GVL_IFOV.uiLaserEcState = UINT#8) AND (GVL_IFOV.uiAxisEcState = UINT#8);
fbGalvo(xIoValid := xBus, xEnabled := GVL_IFOV.qGalvoFlags <> UINT#0,
    uiStatus := GVL_IFOV.iGalvoStatus, uiAck := GVL_IFOV.iGalvoAck,
    uiCounter := GVL_IFOV.iGalvoFrames, uiPreviousSent := GVL_IFOV.qGalvoSequence, ulNow100ns := ulNow);
xCanWrite := (fbCoordinator.uiState = UINT#0) AND NOT fbPlayer.xRunning
    AND NOT GVL_IFOV.Axis.Status.ExtSetPointGenEnabled
    AND (GVL_IFOV.Axis.Status.StandStill OR NOT fbNc.xPowered)
    AND ((GVL_IFOV.qLaserFlags AND UINT#16#0300) = UINT#0);
fbLoader(xExecute := GVL_IFOV.xLoad, xAllowed := xCanWrite,
    sFile := GVL_IFOV.sJobFile, aPoints := GVL_IFOV.aPoints);
xValidateEdge := GVL_IFOV.xValidate AND NOT xValidatePrev;
xValidatePrev := GVL_IFOV.xValidate;
IF xValidateEdge AND xCanWrite AND NOT fbLoader.xBusy THEN
    GVL_IFOV.stActiveConfig := GVL_IFOV.stConfig;
END_IF;
fbPreflight(xExecute := xValidateEdge, xAllowed := xCanWrite AND NOT fbLoader.xBusy,
    xLoaded := fbLoader.xReady, stHeader := fbLoader.stHeader,
    stCfg := GVL_IFOV.stActiveConfig, aPoints := GVL_IFOV.aPoints);
xValidated := fbPreflight.xValid AND fbLoader.xReady AND NOT fbLoader.xBusy
    AND (fbPreflight.udiValidatedJob = fbLoader.stHeader.udiJobId)
    AND GVL_IFOV.stConfig.xWorkOriginValid AND GVL_IFOV.stConfig.xWorkFieldValid
    AND (GVL_IFOV.stActiveConfig.udiWorkRevision = GVL_IFOV.stConfig.udiWorkRevision);

udiCandidate := UDINT#0;
IF (fbCoordinator.uiState = UINT#40) OR (fbCoordinator.uiState = UINT#50)
   OR (fbCoordinator.uiState = UINT#60) THEN udiCandidate := fbPlayer.udiIndex; END_IF;
xPointOk := FALSE;
lrFirst := LREAL#0.0; lrFinal := LREAL#0.0;
IF fbLoader.xReady AND (fbLoader.stHeader.udiCount >= UDINT#2)
   AND (fbLoader.stHeader.udiCount <= UDINT#16384) THEN
    udiLast := fbLoader.stHeader.udiCount - UDINT#1;
    lrFirst := GVL_IFOV.stActiveConfig.lrAxisBase + INT_TO_LREAL(GVL_IFOV.stActiveConfig.iWorkAxisDirection) * GVL_IFOV.aPoints[0].lrAxisPos;
    lrFinal := GVL_IFOV.stActiveConfig.lrAxisBase + INT_TO_LREAL(GVL_IFOV.stActiveConfig.iWorkAxisDirection) * GVL_IFOV.aPoints[udiLast].lrAxisPos;
    IF udiCandidate <= udiLast THEN
        stCandidate := GVL_IFOV.aPoints[udiCandidate];
        lrCodeX := (stCandidate.lrGalvoX * INT_TO_LREAL(GVL_IFOV.stActiveConfig.iWorkGalvoDirectionX) + GVL_IFOV.stActiveConfig.lrGalvoBaseX) * GVL_IFOV.stActiveConfig.lrGalvoScaleX + GVL_IFOV.stActiveConfig.lrGalvoZeroX;
        lrCodeY := (stCandidate.lrGalvoY * INT_TO_LREAL(GVL_IFOV.stActiveConfig.iWorkGalvoDirectionY) + GVL_IFOV.stActiveConfig.lrGalvoBaseY) * GVL_IFOV.stActiveConfig.lrGalvoScaleY + GVL_IFOV.stActiveConfig.lrGalvoZeroY;
        lrPos := GVL_IFOV.stActiveConfig.lrAxisBase + INT_TO_LREAL(GVL_IFOV.stActiveConfig.iWorkAxisDirection) * stCandidate.lrAxisPos;
        xPointOk := xValidated AND (stCandidate.udiIndex = udiCandidate) AND (stCandidate.usValid = USINT#1)
            AND (lrPos >= GVL_IFOV.stActiveConfig.lrAxisMin) AND (lrPos <= GVL_IFOV.stActiveConfig.lrAxisMax)
            AND (ABS(stCandidate.lrAxisVel) <= GVL_IFOV.stActiveConfig.lrAxisVmax)
            AND (ABS(stCandidate.lrAxisAcc) <= GVL_IFOV.stActiveConfig.lrAxisAmax)
            AND (ABS(lrCodeX) <= GVL_IFOV.stActiveConfig.lrGalvoLimit)
            AND (ABS(lrCodeY) <= GVL_IFOV.stActiveConfig.lrGalvoLimit)
            AND F_IFOV_WorkPointInside(lrX := stCandidate.lrAxisPos + stCandidate.lrGalvoX,
                lrY := stCandidate.lrGalvoY, lrXMin := GVL_IFOV.stActiveConfig.lrWorkXMin,
                lrYMin := GVL_IFOV.stActiveConfig.lrWorkYMin, lrXMax := GVL_IFOV.stActiveConfig.lrWorkXMax,
                lrYMax := GVL_IFOV.stActiveConfig.lrWorkYMax);
    END_IF;
END_IF;
xFollowing := ABS(GVL_IFOV.Axis.NcToPlc.ActPos - (GVL_IFOV.stActiveConfig.lrAxisBase + INT_TO_LREAL(GVL_IFOV.stActiveConfig.iWorkAxisDirection) * stCommand.lrAxisPos))
    <= GVL_IFOV.stActiveConfig.lrFollowingMax;
xLaserPermit := GVL_IFOV.xLaserPermit AND GVL_IFOV.xLaserInterlockLinked AND GVL_IFOV.xLaserHardwarePermit
    AND GVL_IFOV.xLaserTimingVerified AND GVL_IFOV.xLaserHeartbeatProtectionVerified;
xConfigGate := GVL_IFOV.xTaskPhasingVerified AND xValidated;
IF GVL_IFOV.xLaserMode THEN
    xConfigGate := xConfigGate AND (GVL_IFOV.uiPowerSet >= UINT#2) AND (GVL_IFOV.uiPowerSet <= UINT#1000);
END_IF;
uiPreviousState := fbCoordinator.uiState;
fbCoordinator(xStart := GVL_IFOV.xStart, xStop := GVL_IFOV.xStop, xReset := GVL_IFOV.xReset,
    xJobReady := fbLoader.xReady, xWriterBusy := fbLoader.xBusy, xPreflightOk := xValidated,
    xConfigurationVerified := xConfigGate, xMotionPermit := GVL_IFOV.xMotionPermit,
    xBusQualified := xBus, xGalvoQualified := fbGalvo.xQualified,
    xAxisPowered := fbNc.xPowered, xAxisError := GVL_IFOV.Axis.Status.Error,
    xAxisAtStart := fbNc.xAtStart, xAxisStandstill := GVL_IFOV.Axis.Status.StandStill,
    xExternalEnabled := GVL_IFOV.Axis.Status.ExtSetPointGenEnabled, xNcError := fbNc.xError,
    xLaserMode := GVL_IFOV.xLaserMode, xLaserPermit := xLaserPermit,
    xLaserReady := fbLaser.xReady, xLaserOff := fbLaser.xOffConfirmed, xLaserFault := fbLaser.uiFault <> UINT#0,
    xPlayerDone := fbPlayer.xDone, xPlayerFault := fbPlayer.xFault,
    xPointOk := xPointOk, xFollowingOk := xFollowing, ulNow100ns := ulNow);
IF (uiPreviousState = UINT#0) AND (fbCoordinator.uiState = UINT#20) THEN
    uiActivePower := GVL_IFOV.uiPowerSet;
END_IF;
fbPlayer(xStart := fbCoordinator.xPlaybackStart, xStep := fbCoordinator.xPlaybackStep,
    xAbort := fbCoordinator.xPlaybackAbort,
    xReset := GVL_IFOV.xReset OR ((fbCoordinator.uiState = UINT#20) OR (fbCoordinator.uiState = UINT#30)),
    xLoaded := fbLoader.xReady, xWriterBusy := fbLoader.xBusy,
    udiJobId := fbLoader.stHeader.udiJobId, udiCount := fbLoader.stHeader.udiCount, udiCycleUs := fbLoader.stHeader.udiCycleUs);
IF fbPlayer.xPointReady AND xPointOk AND (fbPlayer.udiCurrent = udiCandidate) THEN
    stCommand := stCandidate;
ELSIF (fbCoordinator.uiState = UINT#20) OR (fbCoordinator.uiState = UINT#30) THEN
    stCommand := GVL_IFOV.aPoints[0];
END_IF;
lrPos := GVL_IFOV.stActiveConfig.lrAxisBase + INT_TO_LREAL(GVL_IFOV.stActiveConfig.iWorkAxisDirection) * stCommand.lrAxisPos;
lrVel := INT_TO_LREAL(GVL_IFOV.stActiveConfig.iWorkAxisDirection) * stCommand.lrAxisVel; lrAcc := INT_TO_LREAL(GVL_IFOV.stActiveConfig.iWorkAxisDirection) * stCommand.lrAxisAcc;
IF fbCoordinator.uiState <> UINT#40 THEN lrVel := LREAL#0.0; lrAcc := LREAL#0.0; END_IF;
xLaserIoHmi := xBus; xPrepareHmi := fbCoordinator.xLaserPrepare;
xMarkHmi := fbCoordinator.xLaserPrepare AND fbPlayer.xPointReady AND xPointOk AND (stCommand.usLaser = USINT#1);
uiPowerHmi := uiActivePower; uiSegmentHmi := stCommand.uiSegment;
IF GVL_IFOV_HMI.xManualLaserActive THEN
    xLaserIoHmi := GVL_IFOV_HMI.xLaserIoValid;
    xPrepareHmi := GVL_IFOV_HMI.xManualLaserPrepare;
    xMarkHmi := GVL_IFOV_HMI.xManualLaserRequest;
    uiPowerHmi := GVL_IFOV_HMI.uiManualPower; uiSegmentHmi := UINT#1;
END_IF;
fbLaser(xIoValid := xLaserIoHmi, xPermit := xLaserPermit,
    xHeartbeatProtectionVerified := GVL_IFOV.xLaserHeartbeatProtectionVerified,
    xLivePower := GVL_IFOV_HMI.xManualLaserActive,
    xPrepare := xPrepareHmi,
    xRequest := xMarkHmi,
    xReset := GVL_IFOV.xReset OR GVL_IFOV_HMI.xManualLaserReset, xStop := GVL_IFOV.xStop,
    uiPowerSet := uiPowerHmi, uiSegmentSet := uiSegmentHmi,
    uiStatus := GVL_IFOV.iLaserStatus, uiAck := GVL_IFOV.iLaserAck, uiCounter := GVL_IFOV.iLaserFrames,
    ulNow100ns := ulNow);
IF NOT GVL_IFOV_HMI.xAxisOverride THEN
fbNc(Axis := GVL_IFOV.Axis,
    xManualEnable := GVL_IFOV.xAxisEnable AND GVL_IFOV.xDiagnosticsLinked AND GVL_IFOV.stActiveConfig.xNcScalingVerified,
    xManualReset := GVL_IFOV.xAxisReset,
    xPositioning := fbCoordinator.xPreposition, xExternalRequest := fbCoordinator.xExternalRequest,
    xFeed := fbCoordinator.xFeedHold,
    xSetpointActive := (fbCoordinator.uiState = UINT#30) OR (fbCoordinator.uiState = UINT#40),
    xStop := fbCoordinator.xStopAxis OR GVL_IFOV.xStop,
    lrFirstPosition := lrFirst, lrFinalPosition := lrFinal, lrPosition := lrPos,
    lrVelocity := lrVel, lrAcceleration := lrAcc,
    lrPositioningV := GVL_IFOV.stActiveConfig.lrPositioningV,
    lrPositioningA := GVL_IFOV.stActiveConfig.lrPositioningA,
    lrStopDeceleration := GVL_IFOV.stActiveConfig.lrStopDeceleration);
END_IF;

// One shared stCommand is used for all three outputs in THIS scan.
GVL_IFOV.qGalvoFlags := UINT#0;
IF fbCoordinator.xGalvoEnable AND xPointOk AND NOT fbNc.xError THEN
    GVL_IFOV.qGalvoX := LREAL_TO_INT((stCommand.lrGalvoX * INT_TO_LREAL(GVL_IFOV.stActiveConfig.iWorkGalvoDirectionX) + GVL_IFOV.stActiveConfig.lrGalvoBaseX) * GVL_IFOV.stActiveConfig.lrGalvoScaleX + GVL_IFOV.stActiveConfig.lrGalvoZeroX);
    GVL_IFOV.qGalvoY := LREAL_TO_INT((stCommand.lrGalvoY * INT_TO_LREAL(GVL_IFOV.stActiveConfig.iWorkGalvoDirectionY) + GVL_IFOV.stActiveConfig.lrGalvoBaseY) * GVL_IFOV.stActiveConfig.lrGalvoScaleY + GVL_IFOV.stActiveConfig.lrGalvoZeroY);
    GVL_IFOV.qGalvoFlags := UINT#1;
END_IF;
IF GVL_IFOV_HMI.xManualGalvoActive THEN
    GVL_IFOV.qGalvoFlags := UINT#0;
    IF GVL_IFOV_HMI.xManualGalvoEnable THEN
        GVL_IFOV.qGalvoX := GVL_IFOV_HMI.iManualGalvoX;
        GVL_IFOV.qGalvoY := GVL_IFOV_HMI.iManualGalvoY;
        GVL_IFOV.qGalvoFlags := UINT#1;
    END_IF;
END_IF;
IF GVL_IFOV.qGalvoSequence = UINT#65535 THEN GVL_IFOV.qGalvoSequence := UINT#0;
ELSE GVL_IFOV.qGalvoSequence := GVL_IFOV.qGalvoSequence + UINT#1; END_IF;
GVL_IFOV.qLaserDuty := fbLaser.uiDuty; GVL_IFOV.qLaserSegment := fbLaser.uiSegment;
GVL_IFOV.qLaserSequence := fbLaser.uiSequence; GVL_IFOV.qLaserFlags := fbLaser.uiFlags;
IF NOT xLaserIoHmi OR (fbNc.xError AND NOT GVL_IFOV_HMI.xManualLaserActive)
   OR NOT xLaserPermit OR GVL_IFOV.xStop
   OR ((fbCoordinator.xPlaybackAbort OR fbPlayer.xFault) AND NOT GVL_IFOV_HMI.xManualLaserActive) THEN
    GVL_IFOV.qLaserDuty := UINT#0; GVL_IFOV.qLaserSegment := UINT#0;
    GVL_IFOV.qLaserFlags := GVL_IFOV.qLaserFlags AND UINT#16#8000;
END_IF;
GVL_IFOV.uiState := fbCoordinator.uiState; GVL_IFOV.uiFault := fbCoordinator.uiFault;
GVL_IFOV.uiLaserState := fbLaser.uiState; GVL_IFOV.uiLaserFault := fbLaser.uiFault;
GVL_IFOV.xJobReady := fbLoader.xReady; GVL_IFOV.xPreflightOk := xValidated;
GVL_IFOV.xBusy := fbCoordinator.xBusy; GVL_IFOV.xDone := fbCoordinator.xDone; GVL_IFOV.xAborted := fbCoordinator.xAborted;
GVL_IFOV.udiPointCount := fbLoader.stHeader.udiCount; GVL_IFOV.udiCurrentPoint := fbPlayer.udiCurrent;
GVL_IFOV.udiLoadError := fbLoader.udiError;
GVL_IFOV.xPlannedLaser := stCommand.usLaser = USINT#1;
GVL_IFOV.xCommandedLaser := (GVL_IFOV.qLaserFlags AND UINT#16#0100) <> UINT#0;
GVL_IFOV.xLoadBusy := fbLoader.xBusy;
GVL_IFOV.xPreflightBusy := fbPreflight.xBusy; GVL_IFOV.xPreflightError := fbPreflight.xError;
GVL_IFOV.uiPreflightError := fbPreflight.uiError; GVL_IFOV.udiBadPoint := fbPreflight.udiBadPoint;
GVL_IFOV.uiPlayerError := fbPlayer.uiError; GVL_IFOV.udiNcError := fbNc.udiError;
GVL_IFOV.xBusQualified := xBus; GVL_IFOV.xGalvoQualified := fbGalvo.xQualified;
GVL_IFOV.xEffectiveLaserPermit := xLaserPermit; GVL_IFOV.xLaserOffConfirmed := fbLaser.xOffConfirmed;
GVL_IFOV.xNcPowered := fbNc.xPowered; GVL_IFOV.xExternalEnabled := fbNc.xExternalEnabled;
GVL_IFOV.xLoadAllowed := xCanWrite;
GVL_IFOV.udiLaserPointCount := fbLoader.udiLaserPoints;
GVL_IFOV.udiFirstLaserIndex := fbLoader.udiFirstLaser;
GVL_IFOV.udiLastLaserIndex := fbLoader.udiLastLaser;
GVL_IFOV.xPreviewValid := FALSE;
IF fbLoader.xReady AND NOT fbLoader.xBusy AND (fbLoader.stHeader.udiCount <= UDINT#16384) THEN
    IF GVL_IFOV.udiPreviewIndex < fbLoader.stHeader.udiCount THEN
        GVL_IFOV.stPreview := GVL_IFOV.aPoints[GVL_IFOV.udiPreviewIndex];
        GVL_IFOV.xPreviewValid := TRUE;
    END_IF;
END_IF;
END_PROGRAM
