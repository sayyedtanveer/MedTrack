import '@testing-library/jest-dom'

// Concurrent suites can delay asynchronous dropdown queries beyond the DOM default.
import { configure } from "@testing-library/react"
configure({ asyncUtilTimeout: 5000 })
