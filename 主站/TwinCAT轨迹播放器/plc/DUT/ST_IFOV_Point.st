{attribute 'pack_mode' := '1'}
TYPE ST_IFOV_Point :
STRUCT
    lrAxisPos   : LREAL; // byte 0, relative mm
    lrAxisVel   : LREAL; // byte 8, mm/s
    lrAxisAcc   : LREAL; // byte 16, mm/s^2
    lrGalvoX    : LREAL; // byte 24, local mm
    lrGalvoY    : LREAL; // byte 32, local mm
    uiSegment   : UINT;  // byte 40, derived continuous laser interval
    usLaser     : USINT; // byte 42, planned permission; never a physical interlock
    usValid     : USINT; // byte 43
    udiIndex    : UDINT; // byte 44
END_STRUCT
END_TYPE
