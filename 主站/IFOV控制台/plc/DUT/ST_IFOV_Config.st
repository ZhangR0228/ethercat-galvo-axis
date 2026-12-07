TYPE ST_IFOV_Config :
STRUCT
    xMappingVerified : BOOL := FALSE;
    xNcScalingVerified : BOOL := FALSE;
    xGalvoCalibrationVerified : BOOL := FALSE;
    lrAxisBase : LREAL := 0.0;
    lrAxisMin : LREAL := 0.0;
    lrAxisMax : LREAL := 0.0;
    lrAxisVmax : LREAL := 110.0;
    lrAxisAmax : LREAL := 1800.0;
    lrFollowingMax : LREAL := 0.0;
    lrGalvoScaleX : LREAL := 0.0; // calibrated codes/mm, signed
    lrGalvoScaleY : LREAL := 0.0;
    lrGalvoZeroX : LREAL := 0.0;  // calibrated code at local zero
    lrGalvoZeroY : LREAL := 0.0;
    lrGalvoLimit : LREAL := 0.0;  // explicit <=32767; no automatic clipping
    lrPositioningV : LREAL := 0.0;
    lrPositioningA : LREAL := 0.0;
    lrStopDeceleration : LREAL := 0.0;
    // Runtime workpiece setup, separate from machine calibration; non-retained.
    xWorkOriginValid, xWorkFieldValid : BOOL;
    udiWorkRevision : UDINT;
    iWorkAxisDirection, iWorkGalvoDirectionX, iWorkGalvoDirectionY : INT := 1;
    lrGalvoBaseX, lrGalvoBaseY : LREAL;
    lrWorkXMin, lrWorkYMin, lrWorkXMax, lrWorkYMax : LREAL;
END_STRUCT
END_TYPE
