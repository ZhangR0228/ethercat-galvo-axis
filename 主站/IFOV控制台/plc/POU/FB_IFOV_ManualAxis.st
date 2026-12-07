FUNCTION_BLOCK FB_IFOV_ManualAxis
VAR_INPUT
    xOwner, xIoValid, xCommissioned, xCommand, xStop : BOOL;
    uiCommand : UINT;
    lrPosition, lrVelocity, lrStep : LREAL;
    stCfg : ST_IFOV_Config;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    xActive, xPowered, xBusy : BOOL;
    uiResult : UINT;
    udiError : UDINT;
END_VAR
VAR
    fbPower : MC_Power;
    fbMove : MC_MoveAbsolute;
    fbReset : MC_Reset;
    fbStop : MC_Stop;
    xEnable, xKeepPower, xStopping, xMovePulse, xResetPulse, xCfg, xStationary : BOOL;
    lrTarget, lrV, lrA, lrD : LREAL;
END_VAR
// IMPLEMENTATION_START
Axis.ReadStatus();
xStationary := Axis.Status.StandStill;
IF Axis.Status.Error AND NOT fbMove.Busy THEN
    IF F_IFOV_HmiNumberOk(Axis.NcToPlc.ActVelo) THEN
        IF ABS(Axis.NcToPlc.ActVelo) <= LREAL#0.01 THEN xStationary := TRUE; END_IF;
    END_IF;
END_IF;
xMovePulse := FALSE; xResetPulse := FALSE;
xCfg := xCommissioned AND stCfg.xNcScalingVerified
    AND F_IFOV_HmiNumberOk(stCfg.lrAxisMin) AND F_IFOV_HmiNumberOk(stCfg.lrAxisMax)
    AND F_IFOV_HmiNumberOk(stCfg.lrAxisVmax) AND F_IFOV_HmiNumberOk(stCfg.lrAxisAmax)
    AND F_IFOV_HmiNumberOk(stCfg.lrStopDeceleration);
IF xCfg THEN
    xCfg := (stCfg.lrAxisMax > stCfg.lrAxisMin) AND (stCfg.lrAxisVmax > LREAL#0.0)
        AND (stCfg.lrAxisAmax > LREAL#0.0) AND (stCfg.lrStopDeceleration >= stCfg.lrAxisAmax);
END_IF;
IF xStop OR ((NOT xOwner OR NOT xIoValid OR NOT xCfg) AND xActive) THEN
    xEnable := FALSE;
    IF xActive THEN xStopping := TRUE; END_IF;
END_IF;
IF xCommand AND xOwner THEN
    uiResult := UINT#0;
    IF uiCommand = UINT#11 THEN
        xEnable := FALSE; IF xActive THEN xStopping := TRUE; END_IF;
    ELSIF NOT xIoValid OR NOT xCfg THEN uiResult := UINT#100;
    ELSIF uiCommand = UINT#10 THEN xEnable := TRUE; xKeepPower := TRUE; lrD := stCfg.lrStopDeceleration;
    ELSIF uiCommand = UINT#12 THEN
        IF xStationary AND NOT Axis.Status.ExtSetPointGenEnabled THEN xResetPulse := TRUE;
        ELSE uiResult := UINT#103; END_IF;
    ELSIF (uiCommand >= UINT#13) AND (uiCommand <= UINT#15) THEN
        IF NOT fbPower.Status THEN uiResult := UINT#101;
        ELSIF fbMove.Busy OR xStopping OR NOT Axis.Status.StandStill THEN uiResult := UINT#103;
        ELSIF NOT F_IFOV_HmiNumberOk(lrPosition) OR NOT F_IFOV_HmiNumberOk(lrVelocity)
            OR NOT F_IFOV_HmiNumberOk(lrStep) OR NOT F_IFOV_HmiNumberOk(Axis.NcToPlc.ActPos) THEN uiResult := UINT#102;
        ELSE
            lrTarget := lrPosition;
            IF uiCommand = UINT#14 THEN lrTarget := Axis.NcToPlc.ActPos + lrStep; END_IF;
            IF uiCommand = UINT#15 THEN lrTarget := Axis.NcToPlc.ActPos - lrStep; END_IF;
            IF (lrTarget < stCfg.lrAxisMin) OR (lrTarget > stCfg.lrAxisMax)
                OR (lrVelocity <= LREAL#0.0) OR (lrVelocity > stCfg.lrAxisVmax)
                OR (((uiCommand = UINT#14) OR (uiCommand = UINT#15)) AND (lrStep <= LREAL#0.0)) THEN uiResult := UINT#102;
            ELSE lrV := lrVelocity; lrA := stCfg.lrAxisAmax; lrD := stCfg.lrStopDeceleration; xMovePulse := TRUE;
            END_IF;
        END_IF;
    END_IF;
END_IF;
IF xStopping AND xStationary AND (fbStop.Done OR Axis.Status.Error) THEN xStopping := FALSE; END_IF;
IF NOT xEnable AND xStationary THEN xKeepPower := FALSE; END_IF;
fbPower(Axis := Axis, Enable := xKeepPower, Enable_Positive := TRUE, Enable_Negative := TRUE, Override := 100.0);
fbReset(Axis := Axis, Execute := xResetPulse);
fbMove(Axis := Axis, Execute := xMovePulse, Position := lrTarget, Velocity := lrV,
    Acceleration := lrA, Deceleration := lrD, Jerk := 0.0);
// A valid commissioning deceleration is required before allowing enable.
fbStop(Axis := Axis, Execute := xStopping, Deceleration := lrD, Jerk := 0.0);
xPowered := fbPower.Status;
xBusy := fbMove.Busy OR xStopping;
xActive := xKeepPower OR fbPower.Status OR fbMove.Busy OR xStopping;
udiError := UDINT#0;
IF fbPower.Error THEN udiError := fbPower.ErrorID;
ELSIF fbMove.Error THEN udiError := fbMove.ErrorID;
ELSIF fbReset.Error THEN udiError := fbReset.ErrorID;
ELSIF fbStop.Error THEN udiError := fbStop.ErrorID;
END_IF;
IF udiError <> UDINT#0 THEN xEnable := FALSE; IF xActive THEN xStopping := TRUE; END_IF; END_IF;
END_FUNCTION_BLOCK
