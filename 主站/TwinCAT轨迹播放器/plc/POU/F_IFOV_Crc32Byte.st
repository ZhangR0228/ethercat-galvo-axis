FUNCTION F_IFOV_Crc32Byte : DWORD
VAR_INPUT
    dwState : DWORD;
    byValue : BYTE;
END_VAR
VAR
    dwWork : DWORD;
    n : INT;
END_VAR
// IMPLEMENTATION_START
dwWork := dwState XOR BYTE_TO_DWORD(byValue);
FOR n := 0 TO 7 DO
    IF (dwWork AND DWORD#1) <> DWORD#0 THEN
        dwWork := SHR(dwWork, 1) XOR DWORD#16#EDB88320;
    ELSE
        dwWork := SHR(dwWork, 1);
    END_IF;
END_FOR;
F_IFOV_Crc32Byte := dwWork;
END_FUNCTION
