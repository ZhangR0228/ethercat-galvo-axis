FUNCTION_BLOCK FB_IFOV_Workspace
VAR_INPUT
    xCommand, xCanEdit, xReferenceLost, xReadyToCapture : BOOL;
    xDirectionReferenceLost : BOOL;
    uiCommand : UINT;
    lrAxisActual, lrGalvoActualX, lrGalvoActualY : LREAL;
    lrReachXMin, lrReachXMax, lrReachYMin, lrReachYMax : LREAL; // machine envelope before origin subtraction
    lrRequestedXMin, lrRequestedYMin, lrRequestedXMax, lrRequestedYMax : LREAL;
    iRequestedAxisDirection, iRequestedGalvoDirectionX, iRequestedGalvoDirectionY : INT := 1;
END_VAR
VAR_OUTPUT
    xOriginValid, xFieldValid, xChanged : BOOL;
    xDirectionsVerified : BOOL;
    iAxisDirection, iGalvoDirectionX, iGalvoDirectionY : INT := 1;
    uiResult : UINT;
    udiRevision : UDINT;
    lrAxisOrigin, lrGalvoOriginX, lrGalvoOriginY : LREAL;
    lrXMin, lrYMin, lrXMax, lrYMax : LREAL;
END_VAR
VAR
    xBoundsOk : BOOL;
END_VAR
// IMPLEMENTATION_START
xChanged := FALSE;
IF xDirectionReferenceLost THEN xDirectionsVerified := FALSE; END_IF;
IF (xReferenceLost OR xDirectionReferenceLost) AND (xOriginValid OR xFieldValid) THEN
    xOriginValid := FALSE; xFieldValid := FALSE; xChanged := TRUE;
END_IF;
IF xCommand THEN
    uiResult := UINT#0;
    IF NOT xCanEdit THEN uiResult := UINT#500;
    ELSIF uiCommand = UINT#52 THEN
        xOriginValid := FALSE; xFieldValid := FALSE; xChanged := TRUE;
    ELSIF uiCommand = UINT#50 THEN
        IF NOT xDirectionsVerified THEN uiResult := UINT#509;
        ELSIF NOT xReadyToCapture OR xReferenceLost
            OR NOT F_IFOV_HmiNumberOk(lrAxisActual) OR NOT F_IFOV_HmiNumberOk(lrGalvoActualX)
            OR NOT F_IFOV_HmiNumberOk(lrGalvoActualY) THEN uiResult := UINT#501;
        ELSE
            lrAxisOrigin := lrAxisActual; lrGalvoOriginX := lrGalvoActualX; lrGalvoOriginY := lrGalvoActualY;
            xOriginValid := TRUE; xFieldValid := FALSE; xChanged := TRUE;
        END_IF;
    ELSIF uiCommand = UINT#51 THEN
        IF NOT xOriginValid THEN uiResult := UINT#502;
        ELSE
            xBoundsOk := F_IFOV_HmiNumberOk(lrRequestedXMin) AND F_IFOV_HmiNumberOk(lrRequestedXMax)
                AND F_IFOV_HmiNumberOk(lrRequestedYMin) AND F_IFOV_HmiNumberOk(lrRequestedYMax)
                AND (lrRequestedXMax > lrRequestedXMin) AND (lrRequestedYMax > lrRequestedYMin)
                AND (lrRequestedXMin <= LREAL#0.0) AND (lrRequestedXMax >= LREAL#0.0)
                AND (lrRequestedYMin <= LREAL#0.0) AND (lrRequestedYMax >= LREAL#0.0);
            IF NOT xBoundsOk THEN uiResult := UINT#503;
            ELSIF (lrRequestedXMin < lrReachXMin - INT_TO_LREAL(iAxisDirection) * lrAxisOrigin - INT_TO_LREAL(iGalvoDirectionX) * lrGalvoOriginX)
                OR (lrRequestedXMax > lrReachXMax - INT_TO_LREAL(iAxisDirection) * lrAxisOrigin - INT_TO_LREAL(iGalvoDirectionX) * lrGalvoOriginX)
                OR (lrRequestedYMin < lrReachYMin - INT_TO_LREAL(iGalvoDirectionY) * lrGalvoOriginY)
                OR (lrRequestedYMax > lrReachYMax - INT_TO_LREAL(iGalvoDirectionY) * lrGalvoOriginY) THEN uiResult := UINT#504;
            ELSIF ((INT_TO_LREAL(iAxisDirection) * (lrAxisActual - lrAxisOrigin) + INT_TO_LREAL(iGalvoDirectionX) * (lrGalvoActualX - lrGalvoOriginX)) < lrRequestedXMin - LREAL#0.001)
                OR ((INT_TO_LREAL(iAxisDirection) * (lrAxisActual - lrAxisOrigin) + INT_TO_LREAL(iGalvoDirectionX) * (lrGalvoActualX - lrGalvoOriginX)) > lrRequestedXMax + LREAL#0.001)
                OR ((INT_TO_LREAL(iGalvoDirectionY) * (lrGalvoActualY - lrGalvoOriginY)) < lrRequestedYMin - LREAL#0.001)
                OR ((INT_TO_LREAL(iGalvoDirectionY) * (lrGalvoActualY - lrGalvoOriginY)) > lrRequestedYMax + LREAL#0.001) THEN uiResult := UINT#505;
            ELSE
                lrXMin := lrRequestedXMin; lrYMin := lrRequestedYMin;
                lrXMax := lrRequestedXMax; lrYMax := lrRequestedYMax;
                xFieldValid := TRUE; xChanged := TRUE;
            END_IF;
        END_IF;
    ELSIF uiCommand = UINT#53 THEN
        IF ((iRequestedAxisDirection <> INT#1) AND (iRequestedAxisDirection <> -INT#1))
            OR ((iRequestedGalvoDirectionX <> INT#1) AND (iRequestedGalvoDirectionX <> -INT#1))
            OR ((iRequestedGalvoDirectionY <> INT#1) AND (iRequestedGalvoDirectionY <> -INT#1)) THEN uiResult := UINT#509;
        ELSE
            iAxisDirection := iRequestedAxisDirection; iGalvoDirectionX := iRequestedGalvoDirectionX; iGalvoDirectionY := iRequestedGalvoDirectionY;
            xDirectionsVerified := TRUE; xOriginValid := FALSE; xFieldValid := FALSE; xChanged := TRUE;
        END_IF;
    END_IF;
END_IF;
IF xChanged THEN
    IF udiRevision = UDINT#4294967295 THEN udiRevision := UDINT#1;
    ELSE udiRevision := udiRevision + UDINT#1; END_IF;
END_IF;
END_FUNCTION_BLOCK
