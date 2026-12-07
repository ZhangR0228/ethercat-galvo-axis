FUNCTION_BLOCK FB_LaserSingleSlaveTest
VAR_INPUT
    xIoValid        : BOOL;  // Actual OP + master/slave WKC diagnostics.
    xPermit         : BOOL;  // External test/interlock permission, not a safety FB.
    xStart          : BOOL;
    xStop           : BOOL;
    xReset          : BOOL;
    uiStatus        : UINT;
    uiAck           : UINT;
    uiCounter       : UINT;
    ulNow100ns      : ULINT; // Current time at this call; one unit = 100 ns.
    uiPowerSet      : UINT := 0;
    uiRepeatSet     : UINT := 1;
    udiPrepareMsSet : UDINT := 15;
    udiOnMsSet      : UDINT := 100;
    udiBlankMsSet   : UDINT := 100;
END_VAR
VAR_OUTPUT
    uiDuty          : UINT;
    uiSegment       : UINT;
    uiSequence      : UINT;
    uiFlags         : UINT;
    uiState         : UINT := 0;
    uiFaultCode     : UINT;
    uiCompleted     : UINT;
    uiAckLag        : UINT;
    xReady          : BOOL;
    xBusy           : BOOL;
    xFault          : BOOL;
    xDone           : BOOL; // Latched until a new accepted Start/Reset.
    xAborted        : BOOL;
    xOffConfirmed   : BOOL; // Software command/status acknowledgement only.
    xLinkQualified  : BOOL;
    xFeedbackLive   : BOOL;
END_VAR
VAR
    xInit           : BOOL;
    xStartPrev      : BOOL;
    xResetPrev      : BOOL;
    xStartEdge      : BOOL;
    xResetEdge      : BOOL;
    xClockOk        : BOOL;
    xRawLink        : BOOL;
    xQualifying     : BOOL;
    xSeqInWindow    : BOOL;
    xPhaseAck       : BOOL;
    xSlaveFault     : BOOL;
    xPhaseSeen      : BOOL;
    xOffTiming      : BOOL;
    xEmitSeen       : BOOL;
    uiOldState      : UINT;
    uiTrip          : UINT;
    uiNextSeq       : UINT;
    uiPreviousSent  : UINT;
    uiPreviousAck   : UINT;
    uiPreviousCount : UINT;
    uiPhaseFirstSeq : UINT;
    uiPhaseBaseCount: UINT;
    uiPower         : UINT;
    uiRepeats       : UINT;
    udiPrepareMs    : UDINT;
    udiOnMs         : UDINT;
    udiBlankMs      : UDINT;
    ulPreviousTime  : ULINT;
    ulQualifyStart  : ULINT;
    ulLastAckTime   : ULINT;
    ulLastCountTime : ULINT;
    ulPhaseStart    : ULINT;
    ulPhaseSeenTime : ULINT;
    ulOffStart      : ULINT;
    ulSentCount     : ULINT;
    ulPhaseFirstCount: ULINT;
END_VAR

// Implementation. Invoke once per 1 ms PLC task; one FB owns one slave.
// States: 0 WAIT_LINK, 10 NEED_RESET, 20 RESET_ASSERT, 30 RESET_RELEASE,
// 40 IDLE, 50 PREPARE, 60 MARK, 70 BLANK, 80 STOPPING, 90 FAULT.
// Fixed timeouts (100 ns): task gap 3 ms; feedback age 5 ms; lag <=4 frames;
// link qualify 50 ms; reset 500 ms; phase response 50 ms;
// off stable 5 ms; stop acknowledgement 100 ms.
// IMPLEMENTATION_START
xStartEdge := xStart AND NOT xStartPrev;
xResetEdge := xReset AND NOT xResetPrev;
xStartPrev := xStart;
xResetPrev := xReset;
uiOldState := uiState;
uiTrip := 0;

IF NOT xInit THEN
    xInit := TRUE;
    ulPreviousTime := ulNow100ns;
    ulLastAckTime := ulNow100ns;
    ulLastCountTime := ulNow100ns;
    uiPreviousAck := uiAck;
    uiPreviousCount := uiCounter;
    ulPhaseStart := ulNow100ns;
    xClockOk := TRUE;
ELSE
    xClockOk := FALSE;
    IF ulNow100ns > ulPreviousTime THEN
        xClockOk := (ulNow100ns - ulPreviousTime) <= ULINT#30000;
    END_IF;
END_IF;

// Rebase timestamps after a clock reversal; active states still trip below.
IF ulNow100ns < ulPreviousTime THEN
    ulLastAckTime := ulNow100ns;
    ulLastCountTime := ulNow100ns;
    ulPhaseStart := ulNow100ns;
    ulPhaseSeenTime := ulNow100ns;
    ulOffStart := ulNow100ns;
END_IF;
IF uiAck <> uiPreviousAck THEN
    ulLastAckTime := ulNow100ns;
END_IF;
IF uiCounter <> uiPreviousCount THEN
    ulLastCountTime := ulNow100ns;
END_IF;
xFeedbackLive := ((ulNow100ns - ulLastAckTime) <= ULINT#50000)
    AND ((ulNow100ns - ulLastCountTime) <= ULINT#50000);

// Do subtraction in UDINT, then wrap explicitly: no UINT overflow assumption.
uiAckLag := UDINT_TO_UINT((UINT_TO_UDINT(uiPreviousSent) + UDINT#65536
    - UINT_TO_UDINT(uiAck)) MOD UDINT#65536);
xSeqInWindow := (ulSentCount > ULINT#0) AND (uiAckLag <= UINT#4);
xSlaveFault := (uiStatus AND UINT#16#0300) <> UINT#0;
xRawLink := xIoValid AND ((uiStatus AND UINT#16#0001) <> UINT#0);

IF xRawLink AND xClockOk AND xFeedbackLive THEN
    IF NOT xQualifying THEN
        xQualifying := TRUE;
        ulQualifyStart := ulNow100ns;
    END_IF;
    xLinkQualified := (ulNow100ns - ulQualifyStart) >= ULINT#500000;
ELSE
    xQualifying := FALSE;
    xLinkQualified := FALSE;
END_IF;

// Confirm that the returned sequence is at/after this phase's FIRST command,
// not merely an old all-zero status. Each phase is shorter than 32768 cycles.
xPhaseAck := FALSE;
IF (ulSentCount >= ulPhaseFirstCount) AND (ulPhaseFirstCount > ULINT#0) THEN
    xPhaseAck := xSeqInWindow AND xFeedbackLive
        AND (uiCounter <> uiPhaseBaseCount)
        AND (((UINT_TO_UDINT(uiAck) + UDINT#65536
            - UINT_TO_UDINT(uiPhaseFirstSeq)) MOD UDINT#65536) < UDINT#32768);
END_IF;

IF uiState = UINT#0 THEN
    IF xLinkQualified THEN
        uiState := 10;
    END_IF;

ELSIF uiState = UINT#10 THEN
    IF NOT xLinkQualified THEN
        uiState := 0;
    END_IF;

ELSIF uiState = UINT#20 THEN
    IF xPhaseAck AND NOT xSlaveFault
       AND ((uiStatus AND UINT#16#0003) = UINT#16#0003)
       AND ((uiStatus AND UINT#16#001C) = UINT#0) THEN
        uiState := 30;
    ELSIF (ulNow100ns - ulPhaseStart) >= ULINT#5000000 THEN
        uiTrip := 5;
    END_IF;

ELSIF uiState = UINT#30 THEN
    IF xPhaseAck AND NOT xSlaveFault
       AND ((uiStatus AND UINT#16#0003) = UINT#16#0003)
       AND ((uiStatus AND UINT#16#001C) = UINT#0) THEN
        IF NOT xOffTiming THEN
            xOffTiming := TRUE;
            ulOffStart := ulNow100ns;
        END_IF;
        IF (ulNow100ns - ulOffStart) >= ULINT#50000 THEN
            uiState := 40;
            uiFaultCode := 0;
            xOffConfirmed := TRUE;
        END_IF;
    ELSE
        xOffTiming := FALSE;
    END_IF;
    IF (uiState = UINT#30) AND ((ulNow100ns - ulPhaseStart) >= ULINT#1000000) THEN
        uiTrip := 10;
    END_IF;

ELSIF uiState = UINT#40 THEN
    IF (uiStatus AND UINT#16#0014) <> UINT#0 THEN
        uiTrip := 11;
    ELSIF xStartEdge AND NOT xReset AND NOT xStop AND xPermit AND xLinkQualified THEN
        IF (uiPowerSet < UINT#2) OR (uiPowerSet > UINT#1000)
           OR (uiRepeatSet < UINT#1) OR (uiRepeatSet > UINT#20)
           OR (udiPrepareMsSet < UDINT#15) OR (udiPrepareMsSet > UDINT#5000)
           OR (udiOnMsSet < UDINT#10) OR (udiOnMsSet > UDINT#1000)
           OR (udiBlankMsSet < UDINT#5) OR (udiBlankMsSet > UDINT#5000) THEN
            uiTrip := 6;
        ELSE
            uiPower := uiPowerSet;
            uiRepeats := uiRepeatSet;
            udiPrepareMs := udiPrepareMsSet;
            udiOnMs := udiOnMsSet;
            udiBlankMs := udiBlankMsSet;
            uiCompleted := 0;
            xDone := FALSE;
            xAborted := FALSE;
            xOffConfirmed := FALSE;
            uiState := 50;
        END_IF;
    END_IF;

ELSIF uiState = UINT#50 THEN
    IF xPhaseSeen AND xPhaseAck AND ((uiStatus AND UINT#16#001F) <> UINT#16#0007) THEN
        uiTrip := 7;
    END_IF;
    IF xPhaseAck AND ((uiStatus AND UINT#16#001F) = UINT#16#0007) THEN
        IF NOT xPhaseSeen THEN
            xPhaseSeen := TRUE;
            ulPhaseSeenTime := ulNow100ns;
        END_IF;
    END_IF;
    IF xPhaseSeen THEN
        IF (ulNow100ns - ulPhaseSeenTime) >= (UDINT_TO_ULINT(udiPrepareMs) * ULINT#10000) THEN
            uiState := 60;
        END_IF;
    ELSIF (ulNow100ns - ulPhaseStart) >= ULINT#500000 THEN
        uiTrip := 7;
    END_IF;

ELSIF uiState = UINT#60 THEN
    IF xPhaseAck AND ((uiStatus AND UINT#16#001F) = UINT#16#001F) THEN
        xEmitSeen := TRUE;
    END_IF;
    IF xEmitSeen AND xPhaseAck AND ((uiStatus AND UINT#16#001F) <> UINT#16#001F) THEN
        uiTrip := 14;
    END_IF;
    IF (ulNow100ns - ulPhaseStart) >= (UDINT_TO_ULINT(udiOnMs) * ULINT#10000) THEN
        IF NOT xEmitSeen THEN
            uiTrip := 8;
        ELSE
            uiCompleted := uiCompleted + UINT#1;
            IF uiCompleted < uiRepeats THEN
                uiState := 70;
            ELSE
                uiState := 80;
            END_IF;
        END_IF;
    ELSIF NOT xEmitSeen AND ((ulNow100ns - ulPhaseStart) >= ULINT#500000) THEN
        uiTrip := 8;
    END_IF;

ELSIF uiState = UINT#70 THEN
    IF xPhaseSeen AND xPhaseAck AND ((uiStatus AND UINT#16#001F) <> UINT#16#0007) THEN
        uiTrip := 9;
    END_IF;
    IF xPhaseAck AND ((uiStatus AND UINT#16#001F) = UINT#16#0007) THEN
        IF NOT xPhaseSeen THEN
            xPhaseSeen := TRUE;
            ulPhaseSeenTime := ulNow100ns;
        END_IF;
    END_IF;
    IF xPhaseSeen THEN
        IF (ulNow100ns - ulPhaseSeenTime) >= (UDINT_TO_ULINT(udiBlankMs) * ULINT#10000) THEN
            uiState := 60;
        END_IF;
    ELSIF (ulNow100ns - ulPhaseStart) >= ULINT#500000 THEN
        uiTrip := 9;
    END_IF;

ELSIF uiState = UINT#80 THEN
    IF xPhaseAck AND NOT xSlaveFault
       AND ((uiStatus AND UINT#16#0003) = UINT#16#0003)
       AND ((uiStatus AND UINT#16#001C) = UINT#0) THEN
        IF NOT xOffTiming THEN
            xOffTiming := TRUE;
            ulOffStart := ulNow100ns;
        END_IF;
        IF (ulNow100ns - ulOffStart) >= ULINT#50000 THEN
            uiState := 40;
            xOffConfirmed := TRUE;
            xDone := NOT xAborted;
        END_IF;
    ELSE
        xOffTiming := FALSE;
    END_IF;
    IF (uiState = UINT#80) AND ((ulNow100ns - ulPhaseStart) >= ULINT#1000000) THEN
        uiTrip := 10;
    END_IF;

ELSIF uiState = UINT#90 THEN
    // Fault remains latched through link recovery. Only Reset may leave it.
    uiState := 90;
ELSE
    uiTrip := 12;
END_IF;

// A Reset is accepted only while not running, with Start and Stop released.
// Permission is not required to clear a fault with every laser output OFF.
IF xResetEdge AND NOT xStart AND NOT xStop AND xLinkQualified
   AND ((uiOldState = UINT#10) OR (uiOldState = UINT#40) OR (uiOldState = UINT#90)) THEN
    uiState := 20;
    uiTrip := 0;
    xDone := FALSE;
    xAborted := FALSE;
    xOffConfirmed := FALSE;
END_IF;

// Stop outranks all active test phases, including a simultaneous Start.
IF xStop AND ((uiState = UINT#50) OR (uiState = UINT#60) OR (uiState = UINT#70)) THEN
    uiState := 80;
    xAborted := TRUE;
END_IF;

// Global guards use the state at scan entry: a state transition cannot hide
// a communication/timing fault in this scan. Reset is allowed to clear only
// firmware fault bits, never to bypass link/timing validity.
IF (uiOldState >= UINT#20) AND (uiOldState <= UINT#80) THEN
    IF NOT xClockOk THEN
        uiTrip := 1;
    ELSIF NOT xRawLink THEN
        uiTrip := 2;
    ELSIF (uiOldState <> UINT#20) AND (NOT xFeedbackLive OR NOT xSeqInWindow) THEN
        uiTrip := 3;
    ELSIF (uiOldState <> UINT#20) AND xSlaveFault THEN
        uiTrip := 4;
    ELSIF (uiOldState <> UINT#20) AND ((uiStatus AND UINT#16#0002) = UINT#0) THEN
        uiTrip := 3;
    END_IF;
END_IF;
IF ((uiOldState = UINT#50) OR (uiOldState = UINT#60) OR (uiOldState = UINT#70)) AND NOT xPermit THEN
    uiTrip := 13;
END_IF;
IF (uiOldState = UINT#50) AND ((uiStatus AND UINT#16#0010) <> UINT#0) THEN
    uiTrip := 11;
END_IF;

IF uiTrip <> UINT#0 THEN
    IF uiFaultCode = UINT#0 THEN
        uiFaultCode := uiTrip;
    END_IF;
    uiState := 90;
    xDone := FALSE;
    xOffConfirmed := FALSE;
END_IF;

// Increment on EVERY task call, including idle, blank, stopping and fault.
IF uiSequence = UINT#65535 THEN
    uiNextSeq := 0;
ELSE
    uiNextSeq := uiSequence + UINT#1;
END_IF;
IF uiState <> uiOldState THEN
    ulPhaseStart := ulNow100ns;
    uiPhaseFirstSeq := uiNextSeq;
    ulPhaseFirstCount := ulSentCount + ULINT#1;
    uiPhaseBaseCount := uiCounter;
    xPhaseSeen := FALSE;
    xOffTiming := FALSE;
    xEmitSeen := FALSE;
END_IF;

// Generate the process image ONCE, after all guards/transitions.
uiDuty := 0;
uiSegment := 0;
uiFlags := 0;
IF uiState = UINT#20 THEN
    uiFlags := UINT#16#8000;
ELSIF (uiState = UINT#50) OR (uiState = UINT#70) THEN
    uiFlags := UINT#16#0200;
ELSIF uiState = UINT#60 THEN
    uiDuty := uiPower;
    uiSegment := uiCompleted + UINT#1;
    uiFlags := UINT#16#0301;
END_IF;
// Last output barrier: no RUN/REQUEST when permission or diagnostics fail.
IF NOT xRawLink OR NOT xClockOk OR (uiState = UINT#90) THEN
    uiDuty := 0;
    uiSegment := 0;
    uiFlags := 0;
ELSIF NOT xPermit OR xStop THEN
    uiDuty := 0;
    uiSegment := 0;
    uiFlags := uiFlags AND UINT#16#8000;
END_IF;
uiSequence := uiNextSeq;
uiPreviousSent := uiSequence;
ulSentCount := ulSentCount + ULINT#1;
uiPreviousAck := uiAck;
uiPreviousCount := uiCounter;
ulPreviousTime := ulNow100ns;
xBusy := (uiState = UINT#20) OR (uiState = UINT#30)
    OR (uiState = UINT#50) OR (uiState = UINT#60)
    OR (uiState = UINT#70) OR (uiState = UINT#80);
xReady := (uiState = UINT#40) AND xLinkQualified AND xFeedbackLive
    AND xSeqInWindow AND NOT xSlaveFault AND xOffConfirmed AND (uiFaultCode = UINT#0);
xFault := uiFaultCode <> UINT#0;
END_FUNCTION_BLOCK
