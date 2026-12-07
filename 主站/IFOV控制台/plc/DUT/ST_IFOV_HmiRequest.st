{attribute 'pack_mode' := '1'}
TYPE ST_IFOV_HmiRequest :
STRUCT
    udiMagic : UDINT;
    uiVersion : UINT;
    uiMode : UINT; // 10 axis,20 galvo,30 laser,40 trajectory
    udiSession : UDINT;
    udiHeartbeat : UDINT;
    udiCommandId : UDINT;
    uiCommand : UINT;
    uiFlags : UINT; // bit0 hold-to-mark; bit1 trajectory laser mode; bit2 laser permit
    lrPosition : LREAL;
    lrVelocity : LREAL;
    lrStep : LREAL;
    lrGalvoX : LREAL;
    lrGalvoY : LREAL;
    uiPower : UINT;
    uiSegment : UINT;
    udiLaserOnMs : UDINT := 100; // timed manual MARK window, 10..60000 ms
    sJobFile : STRING(255);
    uiCoordinateFrame : UINT; // 0 machine/calibrated coordinates, 1 work components
    lrWorkXMin, lrWorkYMin, lrWorkXMax, lrWorkYMax : LREAL;
    iAxisDirection, iGalvoDirectionX, iGalvoDirectionY : INT := 1;
END_STRUCT
END_TYPE
