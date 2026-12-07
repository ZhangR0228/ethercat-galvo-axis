FUNCTION_BLOCK FB_IFOV_Coordinator
VAR_INPUT
    xStart, xStop, xReset : BOOL;
    xJobReady, xWriterBusy, xPreflightOk : BOOL;
    xConfigurationVerified, xMotionPermit : BOOL;
    xBusQualified, xGalvoQualified : BOOL;
    xAxisPowered, xAxisError, xAxisAtStart, xAxisStandstill : BOOL;
    xExternalEnabled, xNcError : BOOL;
    xLaserMode, xLaserPermit, xLaserReady, xLaserOff, xLaserFault : BOOL;
    xPlayerDone, xPlayerFault, xPointOk, xFollowingOk : BOOL;
    ulNow100ns : ULINT;
END_VAR
VAR_OUTPUT
    uiState : UINT; // 0 idle;20 position;30 prepare;40 play;50 finish;60 release;70 abort;90 fault
    uiFault : UINT;
    xBusy, xDone, xAborted : BOOL;
    xPreposition, xExternalRequest, xFeedHold, xStopAxis : BOOL;
    xGalvoEnable, xLaserPrepare, xPlaybackStart, xPlaybackStep, xPlaybackAbort : BOOL;
    xLoadAllowed : BOOL;
END_VAR
VAR
    xInit, xStartPrev, xResetPrev, xStartEdge, xResetEdge : BOOL;
    xClockOk, xActive, xFinishTiming, xLockedLaser : BOOL;
    uiOldState, uiTrip : UINT;
    ulPrevious, ulPhase, ulStable : ULINT;
END_VAR
// IMPLEMENTATION_START
xStartEdge := xStart AND NOT xStartPrev;
xResetEdge := xReset AND NOT xResetPrev;
xStartPrev := xStart;
xResetPrev := xReset;
uiOldState := uiState;
uiTrip := UINT#0;
xPlaybackStart := FALSE;
IF NOT xInit THEN
    xInit := TRUE;
    ulPrevious := ulNow100ns;
    ulPhase := ulNow100ns;
    xClockOk := TRUE;
ELSE
    xClockOk := FALSE;
    IF ulNow100ns > ulPrevious THEN
        xClockOk := (ulNow100ns - ulPrevious) <= ULINT#20000;
    END_IF;
END_IF;
IF ulNow100ns < ulPrevious THEN
    ulPhase := ulNow100ns;
    ulStable := ulNow100ns;
END_IF;
xActive := (uiOldState >= UINT#20) AND (uiOldState <= UINT#60);

IF uiState = UINT#0 THEN
    IF xStartEdge AND NOT xStop AND NOT xReset THEN
        xDone := FALSE;
        xAborted := FALSE;
        IF NOT xJobReady OR xWriterBusy OR NOT xPreflightOk THEN
            uiTrip := UINT#1;
        ELSIF NOT xConfigurationVerified OR NOT xMotionPermit THEN
            uiTrip := UINT#2;
        ELSIF NOT xBusQualified OR NOT xGalvoQualified THEN
            uiTrip := UINT#3;
        ELSIF NOT xAxisPowered OR xAxisError OR xNcError OR NOT xAxisStandstill THEN
            uiTrip := UINT#4;
        ELSIF NOT xLaserOff OR xLaserFault THEN
            uiTrip := UINT#5;
        ELSIF xLaserMode AND NOT xLaserPermit THEN
            uiTrip := UINT#6;
        ELSE
            xLockedLaser := xLaserMode;
            uiState := UINT#20;
        END_IF;
    END_IF;
ELSIF uiState = UINT#20 THEN
    IF xAxisAtStart AND xAxisStandstill AND ((ulNow100ns - ulPhase) >= ULINT#500000) THEN
        uiState := UINT#30;
    ELSIF (ulNow100ns - ulPhase) > ULINT#300000000 THEN
        uiTrip := UINT#7;
    END_IF;
ELSIF uiState = UINT#30 THEN
    IF xExternalEnabled AND ((NOT xLockedLaser AND xLaserOff) OR (xLockedLaser AND xLaserReady)) THEN
        uiState := UINT#40;
        xPlaybackStart := TRUE;
    ELSIF (ulNow100ns - ulPhase) > ULINT#50000000 THEN
        uiTrip := UINT#8;
    END_IF;
ELSIF uiState = UINT#40 THEN
    IF xPlayerDone THEN
        uiState := UINT#50;
    END_IF;
ELSIF uiState = UINT#50 THEN
    IF xAxisStandstill AND xLaserOff THEN
        IF NOT xFinishTiming THEN
            ulStable := ulNow100ns;
            xFinishTiming := TRUE;
        END_IF;
        IF (ulNow100ns - ulStable) >= ULINT#500000 THEN
            uiState := UINT#60;
        END_IF;
    ELSE
        xFinishTiming := FALSE;
    END_IF;
    IF (ulNow100ns - ulPhase) > ULINT#50000000 THEN
        uiTrip := UINT#9;
    END_IF;
ELSIF uiState = UINT#60 THEN
    IF NOT xExternalEnabled AND xAxisStandstill AND xLaserOff THEN
        uiState := UINT#0;
        xDone := TRUE;
    ELSIF (ulNow100ns - ulPhase) > ULINT#10000000 THEN
        uiTrip := UINT#10;
    END_IF;
ELSIF uiState = UINT#70 THEN
    IF xAxisStandstill AND NOT xExternalEnabled AND xLaserOff THEN
        uiState := UINT#0;
        xAborted := TRUE;
    ELSIF (ulNow100ns - ulPhase) > ULINT#30000000 THEN
        uiTrip := UINT#11;
    END_IF;
ELSIF uiState = UINT#90 THEN
    uiState := UINT#90;
ELSE
    uiTrip := UINT#12;
END_IF;

IF xActive THEN
    IF NOT xClockOk THEN
        uiTrip := UINT#13;
    ELSIF NOT xBusQualified OR NOT xGalvoQualified THEN
        uiTrip := UINT#3;
    ELSIF NOT xMotionPermit THEN
        uiTrip := UINT#14;
    ELSIF xAxisError OR xNcError OR NOT xAxisPowered THEN
        uiTrip := UINT#4;
    ELSIF NOT xJobReady OR xWriterBusy OR NOT xPreflightOk OR xPlayerFault THEN
        uiTrip := UINT#15;
    ELSIF xLaserFault OR (xLockedLaser AND NOT xLaserPermit) THEN
        uiTrip := UINT#6;
    ELSIF ((uiOldState = UINT#40) OR (uiOldState = UINT#50)) AND NOT xExternalEnabled THEN
        uiTrip := UINT#16;
    ELSIF (uiOldState = UINT#40) AND (NOT xPointOk OR NOT xFollowingOk) THEN
        uiTrip := UINT#17;
    END_IF;
END_IF;
IF xStop AND xActive THEN
    uiState := UINT#70;
    xDone := FALSE;
    xPlaybackStart := FALSE;
END_IF;
IF uiTrip <> UINT#0 THEN
    IF uiFault = UINT#0 THEN uiFault := uiTrip; END_IF;
    uiState := UINT#90;
    xDone := FALSE;
    xPlaybackStart := FALSE;
END_IF;
IF xResetEdge AND NOT xStart AND NOT xStop AND xAxisStandstill
   AND NOT xExternalEnabled AND xLaserOff AND xBusQualified THEN
    IF (uiOldState = UINT#0) OR (uiOldState = UINT#90) THEN
        uiState := UINT#0;
        uiFault := UINT#0;
        xDone := FALSE;
        xAborted := FALSE;
        xPlaybackStart := FALSE;
    END_IF;
END_IF;
IF uiState <> uiOldState THEN
    ulPhase := ulNow100ns;
    xFinishTiming := FALSE;
END_IF;
xPreposition := uiState = UINT#20;
xExternalRequest := (uiState = UINT#30) OR (uiState = UINT#40) OR (uiState = UINT#50);
xFeedHold := xExternalRequest OR ((uiState = UINT#60) AND xExternalEnabled);
xPlaybackStep := uiState = UINT#40;
xPlaybackAbort := (uiState = UINT#70) OR (uiState = UINT#90);
xStopAxis := xPlaybackAbort;
xGalvoEnable := (uiState >= UINT#20) AND (uiState <= UINT#60) AND xBusQualified AND xGalvoQualified;
xLaserPrepare := xLockedLaser AND ((uiState = UINT#30) OR (uiState = UINT#40)) AND xLaserPermit;
xBusy := (uiState >= UINT#20) AND (uiState <= UINT#70);
xLoadAllowed := (uiState = UINT#0) AND (xAxisStandstill OR NOT xAxisPowered) AND NOT xStart;
ulPrevious := ulNow100ns;
END_FUNCTION_BLOCK
