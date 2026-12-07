FUNCTION F_IFOV_HmiNumberOk : BOOL
VAR_INPUT
    lrValue : LREAL;
END_VAR
VAR
    p : POINTER TO BYTE;
    xFinite : BOOL;
END_VAR
// IMPLEMENTATION_START
// Inspect the IEEE754 exponent before any floating comparison (NaN/Inf).
p := ADR(lrValue);
xFinite := NOT (((p[7] AND BYTE#16#7F) = BYTE#16#7F) AND ((p[6] AND BYTE#16#F0) = BYTE#16#F0));
F_IFOV_HmiNumberOk := FALSE;
IF xFinite THEN F_IFOV_HmiNumberOk := ABS(lrValue) <= LREAL#1000000.0; END_IF;
END_FUNCTION
