' AIAssistant.xojo_code
' Xojo Module — AI Question Answering via OpenAI
' Demonstrates Xojo's BASIC-like syntax for API integration

Class AIAssistant
  ' Properties
  Dim APIKey As String
  Dim Model As String
  Dim DefaultTargetChars As Integer

  ' Constructor
  Sub Constructor(apiKey As String)
    Self.APIKey = apiKey
    Self.Model = "gpt-4o"
    Self.DefaultTargetChars = 1700
  End Sub

  ' Ask AI a question with configurable response length
  Function AskQuestion(question As String, targetChars As Integer, targetDuration As Integer) As String
    Dim effectiveChars As Integer = targetChars

    ' Convert duration to character count (~15 chars/sec of speech)
    If targetDuration > 0 Then
      effectiveChars = targetDuration * 15
    End If

    If effectiveChars = 0 Then
      effectiveChars = Self.DefaultTargetChars
    End If

    ' Clamp to valid range
    effectiveChars = Max(200, Min(effectiveChars, 20000))

    Dim systemPrompt As String = "You are a helpful assistant. Provide detailed, " + _
      "thorough answers suitable for being read aloud as speech. Your response must " + _
      "be approximately " + Str(effectiveChars) + " characters long. Elaborate with " + _
      "examples, context, and explanation to reach the target length. Do not use " + _
      "markdown, bullet points, or special formatting."

    Dim answer As String = CallOpenAI(systemPrompt, question)
    Return answer
  End Function

  ' Generate code walkthrough narration
  Function GenerateNarration(sourceCode As String) As String
    Dim systemPrompt As String = "You are narrating a code walkthrough video. " + _
      "The viewer is watching syntax-highlighted code scroll by on screen. " + _
      "Describe what the code does section by section, as if you are presenting it. " + _
      "Be engaging and clear. Do not use markdown or special formatting. " + _
      "Speak naturally as if talking to a developer watching the video. " + _
      "Your response should be approximately 3000 characters."

    Dim userMessage As String = "Narrate this code:" + EndOfLine + EndOfLine + sourceCode
    Return CallOpenAI(systemPrompt, userMessage)
  End Function

  ' Private: Call the OpenAI chat completions API
  Function CallOpenAI(systemPrompt As String, userMessage As String) As String
    Dim messages As New JSONItem
    messages.Append(CreateMessage("system", systemPrompt))
    messages.Append(CreateMessage("user", userMessage))

    Dim payload As New JSONItem
    payload.Value("model") = Self.Model
    payload.Value("messages") = messages

    Dim headers As New Dictionary
    headers.Value("Authorization") = "Bearer " + Self.APIKey
    headers.Value("Content-Type") = "application/json"

    Dim response As String = HTTPPost("https://api.openai.com/v1/chat/completions", _
      payload.ToString, headers)

    Dim json As New JSONItem(response)
    Dim choices As JSONItem = json.Value("choices")
    Dim firstChoice As JSONItem = choices.ValueAt(0)
    Dim message As JSONItem = firstChoice.Value("message")

    Return Trim(message.Value("content"))
  End Function

  ' Helper: Create a chat message object
  Function CreateMessage(role As String, content As String) As JSONItem
    Dim msg As New JSONItem
    msg.Value("role") = role
    msg.Value("content") = content
    Return msg
  End Function
End Class
