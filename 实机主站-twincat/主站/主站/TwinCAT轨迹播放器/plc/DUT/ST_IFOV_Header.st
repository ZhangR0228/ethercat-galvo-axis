{attribute 'pack_mode' := '1'}
TYPE ST_IFOV_Header :
STRUCT
    dwMagic       : DWORD; // byte 0, 16#564F4649 = IFOV
    uiVersion     : UINT;  // byte 4, 1
    uiHeaderBytes : UINT;  // byte 6, 32
    uiPointBytes  : UINT;  // byte 8, 48
    uiFlags       : UINT;  // byte 10, bit0: requests exist
    udiCount      : UDINT; // byte 12
    udiCycleUs    : UDINT; // byte 16, template requires 1000
    udiPayload    : UDINT; // byte 20
    dwPayloadCrc  : DWORD; // byte 24, CRC32/IEEE, zlib compatible
    udiJobId      : UDINT; // byte 28, nonzero
END_STRUCT
END_TYPE
