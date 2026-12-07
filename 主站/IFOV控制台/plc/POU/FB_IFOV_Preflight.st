FUNCTION_BLOCK FB_IFOV_Preflight
VAR_INPUT
    xExecute, xAllowed, xLoaded : BOOL;
    stHeader : ST_IFOV_Header;
    stCfg : ST_IFOV_Config; // MAIN snapshots this before validation
END_VAR
VAR_IN_OUT
    aPoints : ARRAY[0..16383] OF ST_IFOV_Point;
END_VAR
VAR_OUTPUT
    xBusy, xValid, xError : BOOL;
    udiValidatedJob, udiBadPoint : UDINT;
    uiError : UINT;
END_VAR
VAR
    xPrevious : BOOL;
    udiCheck, udiLockedJob, udiLockedCount : UDINT;
    j : INT;
    p : ST_IFOV_Point;
    lrAbs, lrX, lrY : LREAL;
END_VAR
// IMPLEMENTATION_START
IF xExecute AND NOT xPrevious AND NOT xBusy THEN
    xValid := FALSE; xError := FALSE; uiError := UINT#0; udiCheck := UDINT#0;
    IF NOT xAllowed OR NOT xLoaded OR (stHeader.udiCount < UDINT#2) OR (stHeader.udiCount > UDINT#16384) THEN
        xError := TRUE; uiError := UINT#1;
    ELSIF NOT stCfg.xMappingVerified OR NOT stCfg.xNcScalingVerified OR NOT stCfg.xGalvoCalibrationVerified
        OR NOT stCfg.xWorkOriginValid OR NOT stCfg.xWorkFieldValid
        OR NOT ((ABS(stCfg.lrAxisBase) <= LREAL#1000000.0)
           AND (stCfg.lrAxisMax > stCfg.lrAxisMin) AND (ABS(stCfg.lrAxisMin) <= LREAL#1000000.0)
           AND (ABS(stCfg.lrAxisMax) <= LREAL#1000000.0)
           AND (stCfg.lrAxisVmax > LREAL#0.0) AND (stCfg.lrAxisVmax <= LREAL#1000000.0)
           AND (stCfg.lrAxisAmax > LREAL#0.0) AND (stCfg.lrAxisAmax <= LREAL#1000000.0)
           AND (stCfg.lrFollowingMax > LREAL#0.0) AND (stCfg.lrFollowingMax <= LREAL#1000.0)
           AND (ABS(stCfg.lrGalvoScaleX) > LREAL#0.0) AND (ABS(stCfg.lrGalvoScaleX) <= LREAL#1000000.0)
           AND (ABS(stCfg.lrGalvoScaleY) > LREAL#0.0) AND (ABS(stCfg.lrGalvoScaleY) <= LREAL#1000000.0)
           AND (ABS(stCfg.lrGalvoZeroX) <= LREAL#32767.0) AND (ABS(stCfg.lrGalvoZeroY) <= LREAL#32767.0)
           AND (stCfg.lrGalvoLimit > LREAL#0.0) AND (stCfg.lrGalvoLimit <= LREAL#32767.0)
           AND (stCfg.lrPositioningV > LREAL#0.0) AND (stCfg.lrPositioningV <= stCfg.lrAxisVmax)
           AND (stCfg.lrPositioningA > LREAL#0.0) AND (stCfg.lrPositioningA <= stCfg.lrAxisAmax)
           AND (stCfg.lrStopDeceleration >= stCfg.lrAxisAmax) AND (stCfg.lrStopDeceleration <= LREAL#1000000.0)) THEN
        xError := TRUE; uiError := UINT#2;
    ELSE
        udiLockedJob := stHeader.udiJobId; udiLockedCount := stHeader.udiCount;
        xBusy := TRUE;
    END_IF;
END_IF;
xPrevious := xExecute;
IF xBusy THEN
    IF NOT xAllowed OR NOT xLoaded OR (stHeader.udiJobId <> udiLockedJob) OR (stHeader.udiCount <> udiLockedCount) THEN
        xError := TRUE; uiError := UINT#3;
    ELSE
        FOR j := 1 TO 16 DO
            IF (udiCheck < udiLockedCount) AND NOT xError THEN
                p := aPoints[udiCheck];
                lrAbs := stCfg.lrAxisBase + INT_TO_LREAL(stCfg.iWorkAxisDirection) * p.lrAxisPos;
                lrX := (p.lrGalvoX * INT_TO_LREAL(stCfg.iWorkGalvoDirectionX) + stCfg.lrGalvoBaseX) * stCfg.lrGalvoScaleX + stCfg.lrGalvoZeroX;
                lrY := (p.lrGalvoY * INT_TO_LREAL(stCfg.iWorkGalvoDirectionY) + stCfg.lrGalvoBaseY) * stCfg.lrGalvoScaleY + stCfg.lrGalvoZeroY;
                IF (p.usValid <> USINT#1) OR (p.udiIndex <> udiCheck)
                   OR NOT ((lrAbs >= stCfg.lrAxisMin) AND (lrAbs <= stCfg.lrAxisMax)
                       AND (ABS(p.lrAxisVel) <= stCfg.lrAxisVmax) AND (ABS(p.lrAxisAcc) <= stCfg.lrAxisAmax)
                       AND (ABS(lrX) <= stCfg.lrGalvoLimit) AND (ABS(lrY) <= stCfg.lrGalvoLimit)
                       AND F_IFOV_WorkPointInside(lrX := p.lrAxisPos + p.lrGalvoX, lrY := p.lrGalvoY,
                           lrXMin := stCfg.lrWorkXMin, lrYMin := stCfg.lrWorkYMin,
                           lrXMax := stCfg.lrWorkXMax, lrYMax := stCfg.lrWorkYMax)) THEN
                    xError := TRUE; uiError := UINT#4; udiBadPoint := udiCheck;
                END_IF;
                udiCheck := udiCheck + UDINT#1;
            END_IF;
        END_FOR;
    END_IF;
    IF xError THEN
        xBusy := FALSE; xValid := FALSE;
    ELSIF udiCheck = udiLockedCount THEN
        xBusy := FALSE; xValid := TRUE; udiValidatedJob := udiLockedJob;
    END_IF;
END_IF;
IF NOT xLoaded OR (stHeader.udiJobId <> udiValidatedJob) THEN xValid := FALSE; END_IF;
END_FUNCTION_BLOCK
