FUNCTION_BLOCK FB_IFOV_LaserStream
VAR_INPUT
    xIoValid, xPermit, xHeartbeatProtectionVerified : BOOL;
    xPrepare, xRequest, xReset, xStop : BOOL;
    xLivePower : BOOL; // only used by the manual console
    uiPowerSet, uiSegmentSet : UINT;
    uiStatus, uiAck, uiCounter : UINT;
    ulNow100ns : ULINT;
END_VAR
VAR_OUTPUT
    uiDuty, uiSegment, uiSequence, uiFlags : UINT;
    uiState, uiFault : UINT;
    xReady, xOffConfirmed, xLinkQualified : BOOL;
END_VAR
VAR
    xInit, xClockOk, xRawLink, xLive, xSeqOk, xQualifying : BOOL;
    xResetPrev, xResetEdge, xPhaseAck, xOffTiming, xPrepareSeen : BOOL;
    xMarkTiming, xBlankTiming : BOOL;
    uiPreviousSent, uiPreviousAck, uiPreviousCounter, uiPhaseSeq, uiPhaseCounter : UINT;
    uiLag, uiOldState, uiTrip, uiPower : UINT;
    ulPrevious, ulAckTime, ulCounterTime, ulQualify, ulPhase, ulOff : ULINT;
    ulPrepareSeen, ulMark, ulBlank, ulSent, ulPhaseFirstSent : ULINT;
END_VAR
// IMPLEMENTATION_START
uiOldState := uiState;
uiTrip := UINT#0;
xResetEdge := xReset AND NOT xResetPrev;
xResetPrev := xReset;
IF NOT xInit THEN
    xInit := TRUE;
    ulPrevious := ulNow100ns;
    ulAckTime := ulNow100ns;
    ulCounterTime := ulNow100ns;
    ulPhase := ulNow100ns;
    uiPreviousAck := uiAck;
    uiPreviousCounter := uiCounter;
    xClockOk := TRUE;
ELSE
    xClockOk := FALSE;
    IF ulNow100ns > ulPrevious THEN
        xClockOk := (ulNow100ns - ulPrevious) <= ULINT#20000;
    END_IF;
END_IF;
IF ulNow100ns < ulPrevious THEN
    ulAckTime := ulNow100ns;
    ulCounterTime := ulNow100ns;
    ulPhase := ulNow100ns;
    ulPrepareSeen := ulNow100ns;
    ulOff := ulNow100ns;
    ulMark := ulNow100ns;
    ulBlank := ulNow100ns;
END_IF;
IF uiAck <> uiPreviousAck THEN ulAckTime := ulNow100ns; END_IF;
IF uiCounter <> uiPreviousCounter THEN ulCounterTime := ulNow100ns; END_IF;
xLive := ((ulNow100ns - ulAckTime) <= ULINT#50000)
    AND ((ulNow100ns - ulCounterTime) <= ULINT#50000);
uiLag := UDINT_TO_UINT((UINT_TO_UDINT(uiPreviousSent) + UDINT#65536 - UINT_TO_UDINT(uiAck)) MOD UDINT#65536);
xSeqOk := (ulSent > ULINT#0) AND (uiLag <= UINT#4);
xRawLink := xIoValid AND ((uiStatus AND UINT#16#0001) <> UINT#0);
IF xRawLink AND xLive AND xClockOk AND xSeqOk THEN
    IF NOT xQualifying THEN xQualifying := TRUE; ulQualify := ulNow100ns; END_IF;
    xLinkQualified := (ulNow100ns - ulQualify) >= ULINT#500000;
ELSE
    xQualifying := FALSE;
    xLinkQualified := FALSE;
END_IF;
xPhaseAck := FALSE;
IF (ulPhaseFirstSent > ULINT#0) AND (ulSent >= ulPhaseFirstSent) THEN
    xPhaseAck := xSeqOk AND xLive AND (uiCounter <> uiPhaseCounter)
        AND (((UINT_TO_UDINT(uiAck) + UDINT#65536 - UINT_TO_UDINT(uiPhaseSeq)) MOD UDINT#65536) < UDINT#32768);
END_IF;

IF uiState = UINT#0 THEN
    IF xLinkQualified THEN uiState := UINT#10; END_IF;
ELSIF uiState = UINT#10 THEN
    IF NOT xLinkQualified THEN uiState := UINT#0; END_IF;
ELSIF uiState = UINT#20 THEN
    IF xPhaseAck AND ((uiStatus AND UINT#16#031F) = UINT#16#0003) THEN
        uiState := UINT#30;
    ELSIF (ulNow100ns - ulPhase) > ULINT#5000000 THEN
        uiTrip := UINT#1;
    END_IF;
ELSIF (uiState = UINT#30) OR (uiState = UINT#80) THEN
    IF xPhaseAck AND ((uiStatus AND UINT#16#031F) = UINT#16#0003) THEN
        IF NOT xOffTiming THEN xOffTiming := TRUE; ulOff := ulNow100ns; END_IF;
        IF (ulNow100ns - ulOff) >= ULINT#50000 THEN
            uiState := UINT#40;
            uiFault := UINT#0;
            xOffConfirmed := TRUE;
        END_IF;
    ELSE
        xOffTiming := FALSE;
    END_IF;
    IF (ulNow100ns - ulPhase) > ULINT#1000000 THEN uiTrip := UINT#2; END_IF;
ELSIF uiState = UINT#40 THEN
    IF (uiStatus AND UINT#16#0014) <> UINT#0 THEN
        uiTrip := UINT#3;
    ELSIF xPrepare AND xPermit AND xHeartbeatProtectionVerified AND NOT xStop THEN
        IF ((NOT xLivePower) AND (uiPowerSet < UINT#2)) OR (uiPowerSet > UINT#1000) THEN
            uiTrip := UINT#4;
        ELSE
            uiPower := uiPowerSet;
            xOffConfirmed := FALSE;
            uiState := UINT#50;
        END_IF;
    END_IF;
ELSIF uiState = UINT#50 THEN
    IF (uiStatus AND UINT#16#0010) <> UINT#0 THEN uiTrip := UINT#5; END_IF;
    IF xPhaseAck AND ((uiStatus AND UINT#16#031F) = UINT#16#0007) THEN
        IF NOT xPrepareSeen THEN xPrepareSeen := TRUE; ulPrepareSeen := ulNow100ns; END_IF;
    END_IF;
    IF xPrepareSeen THEN
        IF (ulNow100ns - ulPrepareSeen) >= ULINT#150000 THEN uiState := UINT#60; END_IF;
    ELSIF (ulNow100ns - ulPhase) > ULINT#500000 THEN
        uiTrip := UINT#6;
    END_IF;
ELSIF uiState = UINT#60 THEN
    IF xLivePower THEN
        IF uiPowerSet > UINT#1000 THEN uiTrip := UINT#4;
        ELSE uiPower := uiPowerSet; END_IF;
    END_IF;
    IF xRequest THEN
        xBlankTiming := FALSE;
        IF uiSegmentSet = UINT#0 THEN uiTrip := UINT#7; END_IF;
        IF NOT xMarkTiming THEN xMarkTiming := TRUE; ulMark := ulNow100ns; END_IF;
        IF ((ulNow100ns - ulMark) > ULINT#500000) AND ((uiStatus AND UINT#16#0010) = UINT#0) THEN
            uiTrip := UINT#8;
        END_IF;
    ELSE
        xMarkTiming := FALSE;
        IF NOT xBlankTiming THEN xBlankTiming := TRUE; ulBlank := ulNow100ns; END_IF;
        IF ((ulNow100ns - ulBlank) > ULINT#50000) AND ((uiStatus AND UINT#16#0010) <> UINT#0) THEN
            uiTrip := UINT#9;
        END_IF;
    END_IF;
ELSIF uiState = UINT#90 THEN
    uiState := UINT#90;
ELSE
    uiTrip := UINT#10;
END_IF;

IF ((uiState = UINT#50) OR (uiState = UINT#60))
   AND (xStop OR NOT xPrepare OR NOT xPermit OR NOT xHeartbeatProtectionVerified) THEN
    uiState := UINT#80;
END_IF;
IF (uiOldState >= UINT#20) AND (uiOldState <= UINT#80) THEN
    IF NOT xClockOk OR NOT xRawLink THEN
        uiTrip := UINT#11;
    ELSIF (uiOldState <> UINT#20) AND (NOT xLive OR NOT xSeqOk OR ((uiStatus AND UINT#16#0002) = UINT#0)) THEN
        uiTrip := UINT#12;
    ELSIF (uiOldState <> UINT#20) AND ((uiStatus AND UINT#16#0300) <> UINT#0) THEN
        uiTrip := UINT#13;
    END_IF;
END_IF;
IF uiTrip <> UINT#0 THEN
    IF uiFault = UINT#0 THEN uiFault := uiTrip; END_IF;
    uiState := UINT#90;
    xOffConfirmed := FALSE;
END_IF;
IF xResetEdge AND NOT xPrepare AND NOT xRequest AND NOT xStop AND xLinkQualified
   AND ((uiOldState = UINT#10) OR (uiOldState = UINT#40) OR (uiOldState = UINT#90)) THEN
    uiState := UINT#20;
END_IF;
IF uiSequence = UINT#65535 THEN uiSequence := UINT#0; ELSE uiSequence := uiSequence + UINT#1; END_IF;
IF uiState <> uiOldState THEN
    ulPhase := ulNow100ns;
    uiPhaseSeq := uiSequence;
    uiPhaseCounter := uiCounter;
    ulPhaseFirstSent := ulSent + ULINT#1;
    xOffTiming := FALSE;
    xPrepareSeen := FALSE;
    xMarkTiming := FALSE;
    xBlankTiming := FALSE;
END_IF;
uiDuty := UINT#0;
uiSegment := UINT#0;
uiFlags := UINT#0;
IF uiState = UINT#20 THEN
    uiFlags := UINT#16#8000;
ELSIF (uiState = UINT#50) OR (uiState = UINT#60) THEN
    uiFlags := UINT#16#0200;
    IF (uiState = UINT#60) AND xRequest AND (uiSegmentSet <> UINT#0) THEN
        uiFlags := UINT#16#0301;
        uiDuty := uiPower;
        uiSegment := uiSegmentSet;
    END_IF;
END_IF;
IF NOT xIoValid OR NOT xClockOk OR (uiState = UINT#90) THEN
    uiFlags := UINT#0; uiDuty := UINT#0; uiSegment := UINT#0;
ELSIF NOT xPermit OR NOT xHeartbeatProtectionVerified OR xStop THEN
    uiFlags := uiFlags AND UINT#16#8000;
    uiDuty := UINT#0; uiSegment := UINT#0;
END_IF;
xReady := (uiState = UINT#60) AND xLinkQualified AND (uiFault = UINT#0);
ulSent := ulSent + ULINT#1;
uiPreviousSent := uiSequence;
uiPreviousAck := uiAck;
uiPreviousCounter := uiCounter;
ulPrevious := ulNow100ns;
END_FUNCTION_BLOCK
