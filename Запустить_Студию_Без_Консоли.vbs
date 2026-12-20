Set WshShell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
currentDir = fso.GetParentFolderName(WScript.ScriptFullName)
batPath = Chr(34) & currentDir & "\Start_Studio.bat" & Chr(34)
WshShell.Run "%comspec% /c " & batPath, 0, False
Set WshShell = Nothing
Set fso = Nothing
