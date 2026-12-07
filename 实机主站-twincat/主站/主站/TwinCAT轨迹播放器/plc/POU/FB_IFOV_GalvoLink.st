FUNCTION_BLOCK FB_IFOV_GalvoLink
VAR_INPUT
    xIoValid, xEnabled : BOOL;
    uiStatus, uiAck, uiCounter, uiPreviousSent : UINT;
    ulNow100ns : ULINT;
END_VAR
VAR_OUTPUT
    xQualified, xFault : BOOL;
    uiLag : UINT;
END_VAR
VAR
    xInit, xQualifying, xClock : BOOL;
    uiAckPrev, uiCounterPrev : UINT;
    ulPrevious, ulAck, ulCounter, ulQualify, ulEnabled : ULINT;
    xEnabledPrev : BOOL;
END_VAR
// IMPLEMENTATION_START
IF NOT xInit THEN
    xInit := TRUE;
    ulAck := ulNow100ns; ulCounter := ulNow100ns; ulPrevious := ulNow100ns;
    xClock := TRUE;
ELSE
    xClock := FALSE;
    IF ulNow100ns > ulPrevious THEN xClock := (ulNow100ns - ulPrevious) <= ULINT#20000; END_IF;
END_IF;
IF ulNow100ns < ulPrevious THEN
    ulAck := ulNow100ns; ulCounter := ulNow100ns; ulQualify := ulNow100ns; ulEnabled := ulNow100ns;
END_IF;
IF uiAck <> uiAckPrev THEN ulAck := ulNow100ns; END_IF;
IF uiCounter <> uiCounterPrev THEN ulCounter := ulNow100ns; END_IF;
IF xEnabled AND NOT xEnabledPrev THEN ulEnabled := ulNow100ns; ulCounter := ulNow100ns; END_IF;
uiLag := UDINT_TO_UINT((UINT_TO_UDINT(uiPreviousSent) + UDINT#65536 - UINT_TO_UDINT(uiAck)) MOD UDINT#65536);
xFault := NOT xIoValid OR NOT xClock OR (uiLag > UINT#4) OR ((ulNow100ns - ulAck) > ULINT#50000);
IF xEnabled AND (((uiStatus AND UINT#16#0002) <> UINT#0)
   OR ((ulNow100ns - ulCounter) > ULINT#2500000)) THEN xFault := TRUE; END_IF;
IF NOT xFault THEN
    IF NOT xQualifying THEN xQualifying := TRUE; ulQualify := ulNow100ns; END_IF;
    xQualified := (ulNow100ns - ulQualify) >= ULINT#500000;
ELSE
    xQualifying := FALSE;
    xQualified := FALSE;
END_IF;
uiAckPrev := uiAck; uiCounterPrev := uiCounter;
xEnabledPrev := xEnabled;
ulPrevious := ulNow100ns;
END_FUNCTION_BLOCK
