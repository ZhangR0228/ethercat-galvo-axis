FUNCTION_BLOCK FB_IFOV_Player
VAR_INPUT
    xStart       : BOOL;
    xStep        : BOOL;
    xAbort       : BOOL;
    xReset       : BOOL;
    xLoaded      : BOOL;
    xWriterBusy  : BOOL;
    udiJobId     : UDINT;
    udiCount     : UDINT;
    udiCycleUs   : UDINT;
END_VAR
VAR_OUTPUT
    udiIndex     : UDINT; // next point to emit
    udiCurrent   : UDINT; // row emitted THIS call, not the next row
    xPointReady  : BOOL;
    xRunning     : BOOL;
    xDone        : BOOL;
    xFault       : BOOL;
    uiError      : UINT;
END_VAR
VAR
    xStartPrev   : BOOL;
    xEdge        : BOOL;
    udiLockedJob : UDINT;
    udiLockedN   : UDINT;
END_VAR
// IMPLEMENTATION_START
xEdge := xStart AND NOT xStartPrev;
xStartPrev := xStart;
xPointReady := FALSE;
IF xReset AND NOT xRunning AND NOT xStart THEN
    xFault := FALSE;
    uiError := UINT#0;
    xDone := FALSE;
    udiIndex := UDINT#0;
    udiCurrent := UDINT#0;
END_IF;
IF xEdge AND NOT xRunning AND NOT xFault AND NOT xAbort THEN
    IF NOT xLoaded OR xWriterBusy OR (udiJobId = UDINT#0)
       OR (udiCount < UDINT#2) OR (udiCount > UDINT#16384)
       OR (udiCycleUs <> UDINT#1000) THEN
        xFault := TRUE;
        uiError := UINT#1;
    ELSE
        udiLockedJob := udiJobId;
        udiLockedN := udiCount;
        udiIndex := UDINT#0;
        udiCurrent := UDINT#0;
        xDone := FALSE;
        xRunning := TRUE;
    END_IF;
END_IF;
IF xRunning AND (NOT xLoaded OR xWriterBusy OR (udiJobId <> udiLockedJob)
   OR (udiCount <> udiLockedN) OR (udiCycleUs <> UDINT#1000)) THEN
    xFault := TRUE;
    uiError := UINT#2;
    xRunning := FALSE;
END_IF;
IF xAbort THEN
    xRunning := FALSE;
    xDone := FALSE;
ELSIF xRunning AND xStep AND NOT xFault THEN
    IF udiIndex >= udiLockedN THEN
        xFault := TRUE;
        uiError := UINT#3;
        xRunning := FALSE;
    ELSE
        udiCurrent := udiIndex;
        xPointReady := TRUE;
        IF (udiIndex + UDINT#1) = udiLockedN THEN
            xRunning := FALSE;
            xDone := TRUE;
        ELSE
            udiIndex := udiIndex + UDINT#1;
        END_IF;
    END_IF;
END_IF;
IF xFault OR xAbort THEN
    xPointReady := FALSE;
END_IF;
END_FUNCTION_BLOCK
