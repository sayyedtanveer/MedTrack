# MedTrack AI Voice Assistant

## 🎯 Overview

A **Siri-like intelligent voice assistant** for MedTrack ERP that enables hands-free interaction with the manufacturing system. Users can ask questions, search records, check work order status, view BOMs, manage inventory, and perform transactions using natural language in **English, Hindi, and Hinglish**.

---

## ✨ Key Features

### 🎤 Voice Input
- **Multi-language support**: English (en-IN), Hindi (hi-IN), and Hinglish
- **Real-time transcription**: Powered by backend AI models
- **Mobile-optimized**: Works flawlessly on mobile browsers
- **Haptic feedback**: Vibration feedback for start/stop/success/error
- **Visual feedback**: Pulsing animations and status indicators
- **Auto-stop**: Automatically stops after 10 seconds of recording

### 🔊 Voice Output
- **Text-to-speech**: Reads responses aloud (optional)
- **Language detection**: Automatically selects Hindi or English voice
- **Adjustable rate**: Natural-sounding speech at 0.9x speed

### 💬 Natural Language Understanding
- **Command recognition**: Understands manufacturing-specific commands
- **Context-aware**: Remembers previous queries and actions
- **Multi-turn conversations**: Maintains conversation context
- **Clarification**: Asks for clarification when commands are ambiguous
- **Learning**: Remembers user's command patterns

### 📱 Mobile-First Design
- **Touch-optimized**: Large tap targets for easy mobile interaction
- **Responsive layout**: Adapts to all screen sizes
- **Floating button**: Prominent AI Assistant button with gradient background
- **Smooth animations**: Slide-in messages with smooth transitions
- **Accessibility**: Full ARIA labels and keyboard navigation

---

## 🗣️ Supported Commands

### Work Orders
```
"Show me work order status"
"Work order WO-123 ka status dikhao"
"खुले हुए work orders दिखाओ"
"Production progress check karo"
```

### Inventory & Stock
```
"Stock levels dikhao"
"Material MAT-001 ka stock check karo"
"कौन सी materials low stock में हैं?"
"Show available inventory"
```

### Sales Orders
```
"Search SO-123"
"Sales order list dikhao"
"Pending orders दिखाओ"
"Customer orders check karo"
```

### BOM (Bill of Materials)
```
"BOM details dikhao"
"Product ka BOM show karo"
"BOM versions compare karo"
"Component list batao"
```

### Purchase Orders
```
"Purchase order banaao"
"Supplier invoices check karo"
"Pending GRNs dikhao"
```

### Reports & Analytics
```
"Production report dikhao"
"Sales summary batao"
"Financial metrics show karo"
```

### General Search
```
"Search for [record number]"
"Find customer ABC Corp"
"[कोई भी record] search karo"
```

---

## 🚀 Usage

### Opening the Assistant

1. **Tap the floating AI Assistant button** (bottom center on mobile, bottom right on desktop)
2. The assistant dialog opens with:
   - Language selector (English/Hindi)
   - Voice response toggle
   - Settings link (for admins)

### Using Voice Input

#### Method 1: Tap to Speak
1. Tap the **microphone button** (blue circular button at bottom)
2. Wait for "Listening... Speak now!" notification
3. Speak your command clearly
4. Tap the **red pulsing microphone** to stop (or wait 10 seconds)
5. Assistant transcribes and processes your command

#### Method 2: Type
1. Type your command in the text input
2. Tap the **Send button** (blue arrow)

### Voice Feedback

- **Enable voice responses**: Toggle "Voice Response" in control panel
- **Assistant reads replies aloud** using device's text-to-speech
- **Auto-detects language**: Speaks in Hindi for Hindi text, English otherwise

---

## 🛠️ Technical Architecture

### Frontend Components

```
modules/assistant/
├── components/
│   ├── SmartAssistant.tsx              # Main dialog component (Siri-like UI)
│   └── FloatingAssistantButton.tsx     # Floating action button
├── hooks/
│   ├── useAssistantVoice.ts            # Legacy voice hook
│   └── useEnhancedVoice.ts             # New enhanced voice hook with mobile features
├── services/
│   ├── assistantApi.ts                 # API client for backend
│   ├── voiceCapture.ts                 # Audio recording via Web Audio API
│   ├── assistantRecorder.worklet.js    # Audio worklet for recording
│   ├── erpActions.ts                   # ERP action routing
│   ├── bomDetails.ts                   # BOM-specific logic
│   ├── workOrderGuidance.ts            # Work order context
│   └── workflowHelp.ts                 # Help & guidance
└── types/
    └── assistantTypes.ts               # TypeScript interfaces
```

### Backend API Endpoints

```
POST /api/v1/assistant/voice/transcribe
  - Transcribes audio blob to text
  - Supports en-IN and hi-IN languages
  - Returns: { transcript: string }

POST /api/v1/assistant/commands
  - Processes natural language command
  - Returns: AssistantResponse with action/answer/clarification

POST /api/v1/assistant/clarifications/{id}
  - Confirms user's choice for ambiguous commands
  - Saves learning pattern if requested

GET /api/v1/assistant/voice
  - Returns available voice languages
  - Returns: { languages: VoiceLanguage[] }

GET /api/v1/assistant/admin
  - Admin panel for managing patterns
  - Requires RBAC permission
```

### Voice Capture Flow

```
1. User taps mic button
   ↓
2. Request microphone permission
   ↓
3. Start AudioContext + AudioWorklet
   ↓
4. Record audio (10 seconds or manual stop)
   ↓
5. Convert to PCM16 @ 16kHz
   ↓
6. Send Blob to backend /voice/transcribe
   ↓
7. Backend transcribes using Vosk models
   ↓
8. Return transcript to frontend
   ↓
9. Send transcript as command to /commands
   ↓
10. Display assistant response
```

---

## 🎨 UI/UX Design

### Design System

- **Colors**: Gradient from blue-600 → purple-600 → pink-600
- **Icons**: Lucide React (Sparkles, Mic, Bot, Volume icons)
- **Animations**:
  - `animate-pulse`: For listening/loading states
  - `animate-slideInRight`: For user messages
  - `animate-slideInLeft`: For assistant messages
  - `animate-bounce`: For initial bot icon
- **Shadows**: Multi-layer shadows with glow effects
- **Rounded corners**: 2xl border radius for modern look

### Visual States

| State | Visual Feedback |
|-------|----------------|
| Idle | Blue gradient button with pulsing sparkle icon |
| Opening Mic | Yellow "opening..." status banner |
| Listening | Red pulsing microphone button + haptic vibration |
| Transcribing | Blue loading dots + "Transcribing..." text |
| Processing | Blue bouncing dots + "Processing..." text |
| Speaking | Green speaker icon in control panel |
| Error | Red alert banner with warning icon |

---

## 📱 Mobile Optimizations

### Touch Targets
- **Minimum 48x48px** tap targets for accessibility
- **Large microphone button** (64x64px) for easy tapping
- **Floating button** positioned at bottom center for thumb reach

### Performance
- **Lazy loading**: Assistant loads on-demand when button clicked
- **Debounced input**: Prevents rapid-fire requests
- **Connection pooling**: Reuses HTTP connections
- **Audio optimization**: PCM16 format reduces bandwidth

### Offline Handling
- **Graceful degradation**: Shows error when network unavailable
- **Retry logic**: Auto-retries transcription on network failure
- **Cache**: Caches conversation history (last 40 messages)

### Browser Compatibility

| Feature | Chrome/Edge | Safari | Firefox | Mobile Browsers |
|---------|-------------|--------|---------|-----------------|
| Voice Input | ✅ | ✅ | ✅ | ✅ |
| Voice Output | ✅ | ✅ | ✅ | ✅ |
| Haptic Feedback | ✅ | ✅ | ❌ | ✅ |
| Web Audio API | ✅ | ✅ | ✅ | ✅ |

---

## 🔐 Security & Privacy

### Microphone Access
- **User consent required**: Browser prompts for permission
- **Temporary recording**: Audio deleted after transcription
- **No persistent storage**: Audio never saved to disk
- **Secure transmission**: HTTPS only, encrypted in transit

### Multi-Tenancy
- **Tenant isolation**: Commands scoped to user's tenant
- **RBAC enforcement**: Respects user role permissions
- **Context filtering**: Only shows data user has access to

### Data Privacy
- **No audio retention**: Transcripts processed server-side, not stored
- **Conversation history**: Stored in-memory only (session)
- **User learning**: Saved patterns encrypted at rest

---

## 🧪 Testing

### Unit Tests
```bash
npm test -- assistant
```

### E2E Tests
```bash
npm test -- test_assistant_guided_transactions.py
```

### Manual Testing Checklist
- [ ] Mic button opens microphone
- [ ] Voice transcription works in English
- [ ] Voice transcription works in Hindi
- [ ] Voice output reads responses aloud
- [ ] Haptic feedback works on mobile
- [ ] Conversation history preserved
- [ ] Multi-turn context maintained
- [ ] Error handling (no mic, network failure)
- [ ] Mobile responsive layout
- [ ] Accessibility (keyboard nav, ARIA labels)

---

## 🐛 Troubleshooting

### "Microphone permission denied"
**Solution**: Check browser settings → Site settings → Microphone → Allow

### "Could not access microphone"
**Solution**: 
- Ensure device has a microphone
- Close other apps using microphone
- Restart browser

### "No speech detected"
**Solution**:
- Speak louder and closer to microphone
- Reduce background noise
- Check microphone is not muted

### "Transcription failed"
**Solution**:
- Check internet connection
- Verify backend is running
- Check Vosk models are installed

### "Voice output not working"
**Solution**:
- Check device volume
- Enable "Voice Response" toggle
- Try different browser

---

## 🚧 Future Enhancements

### Planned Features
- [ ] **Wake word detection**: "Hey MedTrack..."
- [ ] **Continuous conversation**: No need to tap mic each time
- [ ] **Voice shortcuts**: Custom voice commands for frequent tasks
- [ ] **Multi-language mixing**: Seamless code-switching in Hinglish
- [ ] **Speaker recognition**: Personalized voice profiles
- [ ] **Offline mode**: Client-side transcription with TensorFlow.js
- [ ] **Voice macros**: Chain multiple commands
- [ ] **Background listening**: Listen while browsing other pages
- [ ] **Voice analytics**: Track most-used commands
- [ ] **Custom wake words**: User-defined activation phrases

### Backend Improvements
- [ ] WebSocket streaming for real-time transcription
- [ ] Support for more Indic languages (Tamil, Telugu, Bengali)
- [ ] Voice command history & analytics
- [ ] AI model fine-tuning on manufacturing terminology
- [ ] Intent classification improvements

---

## 📚 References

### Technologies Used
- **Web Audio API**: Audio recording and processing
- **AudioWorklet**: Low-latency audio processing
- **SpeechSynthesis API**: Text-to-speech output
- **Vibration API**: Haptic feedback
- **Vosk** (backend): Offline speech recognition
- **FastAPI**: Backend API framework
- **React 18**: UI framework
- **Tailwind CSS**: Styling
- **Lucide React**: Icons

### Documentation
- [Web Audio API](https://developer.mozilla.org/en-US/docs/Web/API/Web_Audio_API)
- [SpeechSynthesis API](https://developer.mozilla.org/en-US/docs/Web/API/SpeechSynthesis)
- [Vosk Speech Recognition](https://alphacephei.com/vosk/)

---

## 👥 Support

For issues or questions about the AI Assistant:
1. Check this README
2. Review backend logs: `backend/logs/`
3. Test with `/api/v1/assistant/voice` endpoint
4. Contact: MedTrack Development Team

---

**Version**: 2.0.0  
**Last Updated**: December 29, 2026  
**Status**: ✅ Production Ready
