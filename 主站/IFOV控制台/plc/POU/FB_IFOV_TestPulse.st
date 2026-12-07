FUNCTION_BLOCK FB_IFOV_TestPulse
VAR_INPUT
    xEnabled, xReady, xHold, xStart, xStop : BOOL;
    udiDurationMs : UDINT := 100;
    ulNow100ns : ULINT;
END_VAR
VAR_OUTPUT
    xRequest : BOOL;
    ulRemaining100ns : ULINT;
    uiState, uiDurationMs : UINT;
END_VAR
VAR
    xInit, xArmed, xHeldPrevious, xActive, xClock, xHeldMode : BOOL;
    xStartPrevious, xStartEdge, xHoldEdge : BOOL;
    ulPrevious, ulStart, ulElapsed, ulDuration : ULINT;
END_VAR
// IMPLEMENTATION_START
xStartEdge := xStart AND NOT xStartPrevious;
xHoldEdge := xHold AND NOT xHeldPrevious;
xClock := FALSE;
IF NOT xInit THEN xInit := TRUE;
ELSIF ulNow100ns > ulPrevious THEN xClock := (ulNow100ns - ulPrevious) <= ULINT#20000; END_IF;
IF NOT xEnabled OR NOT xReady OR xStop OR NOT xClock THEN
    IF xActive THEN uiState := UINT#30; END_IF;
    xArmed := FALSE; xActive := FALSE;
ELSE
    IF NOT xHold THEN
        xArmed := TRUE;
        IF xActive AND xHeldMode THEN xActive := FALSE; uiState := UINT#30; END_IF;
    END_IF;
    IF NOT xActive AND (xStartEdge OR (xHoldEdge AND xArmed)) THEN
        IF (udiDurationMs < UDINT#10) OR (udiDurationMs > UDINT#60000) THEN
            uiState := UINT#90;
        ELSE
            ulStart := ulNow100ns;
            ulDuration := UDINT_TO_ULINT(udiDurationMs) * ULINT#10000;
            uiDurationMs := UDINT_TO_UINT(udiDurationMs);
            xHeldMode := NOT xStartEdge;
            xActive := TRUE; xArmed := FALSE; uiState := UINT#10;
        END_IF;
    END_IF;
END_IF;
ulRemaining100ns := ULINT#0;
IF xActive THEN
    ulElapsed := ulNow100ns - ulStart;
    IF ulElapsed >= ulDuration THEN xActive := FALSE; uiState := UINT#20;
    ELSE ulRemaining100ns := ulDuration - ulElapsed; END_IF;
END_IF;
xRequest := xEnabled AND xReady AND xActive AND NOT xStop AND xClock;
xHeldPrevious := xHold;
xStartPrevious := xStart;
ulPrevious := ulNow100ns;
END_FUNCTION_BLOCK
