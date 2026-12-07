FUNCTION F_IFOV_WorkPointInside : BOOL
VAR_INPUT
    lrX, lrY, lrXMin, lrYMin, lrXMax, lrYMax : LREAL;
END_VAR
// IMPLEMENTATION_START
F_IFOV_WorkPointInside := F_IFOV_HmiNumberOk(lrX) AND F_IFOV_HmiNumberOk(lrY)
    AND (lrXMax > lrXMin) AND (lrYMax > lrYMin)
    AND (lrX >= lrXMin - LREAL#0.001) AND (lrX <= lrXMax + LREAL#0.001)
    AND (lrY >= lrYMin - LREAL#0.001) AND (lrY <= lrYMax + LREAL#0.001);
END_FUNCTION
