FUNCTION_BLOCK FB_IFOV_TestPulse
VAR_INPUT
    xEnabled, xReady, xHold, xStop : BOOL;
    ulNow100ns : ULINT;
END_VAR
VAR_OUTPUT
    xRequest : BOOL;
    ulRemaining100ns : ULINT;
END_VAR
VAR
    xInit, xArmed, xHeldPrevious, xActive, xClock : BOOL;
    ulPrevious, ulStart, ulElapsed : ULINT;
END_VAR
// IMPLEMENTATION_START
xClock := FALSE;
IF NOT xInit THEN xInit := TRUE;
ELSIF ulNow100ns > ulPrevious THEN xClock := (ulNow100ns - ulPrevious) <= ULINT#20000; END_IF;
IF NOT xEnabled OR NOT xReady OR xStop OR NOT xClock THEN
    xArmed := FALSE; xActive := FALSE; xHeldPrevious := xHold;
ELSIF NOT xHold THEN
    xArmed := TRUE; xActive := FALSE; xHeldPrevious := FALSE;
ELSIF NOT xHeldPrevious THEN
    xHeldPrevious := TRUE;
    IF xArmed THEN ulStart := ulNow100ns; xActive := TRUE; xArmed := FALSE; END_IF;
END_IF;
ulRemaining100ns := ULINT#0;
IF xActive THEN
    ulElapsed := ulNow100ns - ulStart;
    IF ulElapsed >= ULINT#1000000 THEN xActive := FALSE;
    ELSE ulRemaining100ns := ULINT#1000000 - ulElapsed; END_IF;
END_IF;
xRequest := xEnabled AND xReady AND xHold AND xActive AND NOT xStop AND xClock;
ulPrevious := ulNow100ns;
END_FUNCTION_BLOCK
