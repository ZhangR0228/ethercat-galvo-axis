FUNCTION_BLOCK FB_IFOV_HmiGate
VAR_INPUT
    xSnapshotOk, xResourcesIdle : BOOL;
    udiSession, udiHeartbeat, udiCommandId : UDINT;
    uiRequestedMode, uiCommand : UINT;
    ulNow100ns : ULINT;
END_VAR
VAR_OUTPUT
    xOwned, xPeerFresh, xCommandPulse, xStop, xLost : BOOL;
    uiMode, uiAcceptedCommand, uiReject : UINT;
    udiOwnerSession, udiAckSession, udiAckCommand : UDINT;
END_VAR
VAR
    xInit, xHeartbeatChanged, xNew, xClockForward : BOOL;
    udiPeer, udiPreviousHeartbeat, udiSeenCommand : UDINT;
    ulPeerTime, ulOwnerTime, ulPreviousTime, ulDelta : ULINT;
END_VAR
// IMPLEMENTATION_START
xCommandPulse := FALSE; xStop := FALSE; xLost := FALSE;
IF NOT xInit THEN
    xInit := TRUE;
    udiPeer := udiSession; udiPreviousHeartbeat := udiHeartbeat;
    udiSeenCommand := udiCommandId;
    ulPeerTime := ulNow100ns; ulOwnerTime := ulNow100ns;
    ulPreviousTime := ulNow100ns;
END_IF;
xClockForward := FALSE;
IF ulNow100ns > ulPreviousTime THEN xClockForward := (ulNow100ns - ulPreviousTime) <= ULINT#20000; END_IF;
IF NOT xClockForward THEN
    IF xOwned THEN xStop := TRUE; xLost := TRUE; END_IF;
    xOwned := FALSE; uiMode := UINT#0; udiOwnerSession := UDINT#0;
    xHeartbeatChanged := FALSE; ulPeerTime := ulNow100ns; ulOwnerTime := ulNow100ns;
END_IF;
IF xSnapshotOk AND (udiSession <> UDINT#0) THEN
    IF udiSession <> udiPeer THEN
        udiPeer := udiSession; udiPreviousHeartbeat := udiHeartbeat;
        udiSeenCommand := udiCommandId; xHeartbeatChanged := FALSE;
        ulPeerTime := ulNow100ns;
    ELSIF udiHeartbeat <> udiPreviousHeartbeat THEN
        udiPreviousHeartbeat := udiHeartbeat; ulPeerTime := ulNow100ns;
        xHeartbeatChanged := TRUE;
        IF xOwned AND (udiSession = udiOwnerSession) THEN ulOwnerTime := ulNow100ns; END_IF;
    END_IF;
END_IF;
xPeerFresh := xSnapshotOk AND xClockForward AND xHeartbeatChanged AND (udiSession = udiPeer)
    AND ((ulNow100ns - ulPeerTime) <= ULINT#5000000);
IF xOwned AND ((ulNow100ns - ulOwnerTime) > ULINT#5000000) THEN
    xOwned := FALSE; uiMode := UINT#0; udiOwnerSession := UDINT#0;
    xStop := TRUE; xLost := TRUE; uiReject := UINT#7;
END_IF;
xNew := FALSE;
IF xSnapshotOk AND (udiSession = udiPeer) AND (udiCommandId <> UDINT#0) THEN
    ulDelta := (UDINT_TO_ULINT(udiCommandId) + ULINT#4294967296 - UDINT_TO_ULINT(udiSeenCommand)) MOD ULINT#4294967296;
    xNew := (ulDelta > ULINT#0) AND (ulDelta < ULINT#2147483648);
END_IF;
IF xNew THEN
    udiSeenCommand := udiCommandId; udiAckSession := udiSession; udiAckCommand := udiCommandId;
    uiReject := UINT#0;
    IF NOT xPeerFresh THEN uiReject := UINT#2;
    ELSIF uiCommand = UINT#3 THEN
        xStop := TRUE; xOwned := FALSE; uiMode := UINT#0; udiOwnerSession := UDINT#0;
        xCommandPulse := TRUE; uiAcceptedCommand := uiCommand;
    ELSIF uiCommand = UINT#1 THEN
        IF xOwned THEN uiReject := UINT#4;
        ELSIF NOT xResourcesIdle THEN uiReject := UINT#3;
        ELSIF (uiRequestedMode <> UINT#10) AND (uiRequestedMode <> UINT#20)
            AND (uiRequestedMode <> UINT#30) AND (uiRequestedMode <> UINT#40)
            AND (uiRequestedMode <> UINT#50) THEN uiReject := UINT#5;
        ELSE
            xOwned := TRUE; uiMode := uiRequestedMode; udiOwnerSession := udiSession;
            ulOwnerTime := ulNow100ns; xCommandPulse := TRUE; uiAcceptedCommand := uiCommand;
        END_IF;
    ELSIF NOT xOwned OR (udiSession <> udiOwnerSession) OR (uiRequestedMode <> uiMode) THEN uiReject := UINT#4;
    ELSIF uiCommand = UINT#2 THEN
        xStop := TRUE; xOwned := FALSE; uiMode := UINT#0; udiOwnerSession := UDINT#0;
        xCommandPulse := TRUE; uiAcceptedCommand := uiCommand;
    ELSIF ((uiMode = UINT#10) AND (uiCommand >= UINT#10) AND (uiCommand <= UINT#15))
        OR ((uiMode = UINT#20) AND (uiCommand >= UINT#20) AND (uiCommand <= UINT#22))
        OR ((uiMode = UINT#30) AND (uiCommand >= UINT#30) AND (uiCommand <= UINT#34))
        OR ((uiMode = UINT#40) AND (((uiCommand >= UINT#40) AND (uiCommand <= UINT#43))
            OR (uiCommand = UINT#10) OR (uiCommand = UINT#11)))
        OR ((uiMode = UINT#50) AND (((uiCommand >= UINT#10) AND (uiCommand <= UINT#15))
            OR ((uiCommand >= UINT#20) AND (uiCommand <= UINT#22))
            OR ((uiCommand >= UINT#50) AND (uiCommand <= UINT#53)))) THEN
        xCommandPulse := TRUE; uiAcceptedCommand := uiCommand;
    ELSE uiReject := UINT#6;
    END_IF;
END_IF;
ulPreviousTime := ulNow100ns;
END_FUNCTION_BLOCK
