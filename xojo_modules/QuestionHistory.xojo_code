' QuestionHistory.xojo_code
' Xojo Module — Question History Persistence
' Demonstrates Xojo's BASIC-like syntax for file I/O and JSON

Class QuestionHistory
  ' Properties
  Dim FilePath As String
  Dim MaxItems As Integer

  ' Constructor
  Sub Constructor(filePath As String)
    Self.FilePath = filePath
    Self.MaxItems = 50
  End Sub

  ' Load history from JSON file
  Function LoadHistory() As HistoryItem()
    Dim items() As HistoryItem

    Dim f As FolderItem = New FolderItem(Self.FilePath)
    If f = Nil Or Not f.Exists Then
      Return items
    End If

    Dim stream As TextInputStream = TextInputStream.Open(f)
    Dim content As String = stream.ReadAll
    stream.Close

    Dim json As New JSONItem(content)
    Dim i As Integer
    For i = 0 To json.Count - 1
      Dim entry As JSONItem = json.ValueAt(i)
      Dim item As New HistoryItem
      item.ID = entry.Value("id")
      item.Question = entry.Value("question")
      item.Answer = entry.Value("answer")
      item.TargetChars = entry.Value("target_chars")
      items.Append(item)
    Next

    Return items
  End Function

  ' Save history to JSON file
  Sub SaveHistory(items() As HistoryItem)
    Dim json As New JSONItem

    Dim limit As Integer = Min(UBound(items), Self.MaxItems - 1)
    Dim i As Integer
    For i = 0 To limit
      Dim entry As New JSONItem
      entry.Value("id") = items(i).ID
      entry.Value("question") = items(i).Question
      entry.Value("answer") = items(i).Answer
      entry.Value("target_chars") = items(i).TargetChars
      json.Append(entry)
    Next

    Dim f As FolderItem = New FolderItem(Self.FilePath)
    Dim stream As TextOutputStream = TextOutputStream.Create(f)
    stream.Write(json.ToString)
    stream.Close
  End Sub

  ' Add a new item to history
  Sub AddItem(question As String, answer As String, targetChars As Integer)
    Dim items() As HistoryItem = LoadHistory()

    Dim newItem As New HistoryItem
    newItem.ID = Left(GenerateUUID(), 8)
    newItem.Question = question
    newItem.Answer = answer
    newItem.TargetChars = targetChars

    ' Prepend to array
    Dim updated() As HistoryItem
    updated.Append(newItem)
    Dim i As Integer
    For i = 0 To UBound(items)
      updated.Append(items(i))
    Next

    SaveHistory(updated)
  End Sub

  ' Delete an item by ID
  Sub DeleteItem(itemID As String)
    Dim items() As HistoryItem = LoadHistory()
    Dim filtered() As HistoryItem

    Dim i As Integer
    For i = 0 To UBound(items)
      If items(i).ID <> itemID Then
        filtered.Append(items(i))
      End If
    Next

    SaveHistory(filtered)
  End Sub
End Class


' History item data
Class HistoryItem
  Dim ID As String
  Dim Question As String
  Dim Answer As String
  Dim TargetChars As Integer

  Sub Constructor()
    Self.ID = ""
    Self.Question = ""
    Self.Answer = ""
    Self.TargetChars = 0
  End Sub
End Class
