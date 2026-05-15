class Logger {
  constructor(context = 'app') {
    this.context = context
    this.requestId = null
  }

  setRequestId(requestId) {
    this.requestId = requestId
  }

  _createLogEntry(level, message, data = {}) {
    return {
      timestamp: new Date().toISOString(),
      level,
      context: this.context,
      message,
      requestId: this.requestId,
      userAgent: navigator.userAgent,
      url: window.location.href,
      ...data
    }
  }

  _log(level, message, data = {}) {
    const logEntry = this._createLogEntry(level, message, data)
    
    const colors = {
      debug: '#888',
      info: '#2196F3',
      warn: '#FF9800',
      error: '#F44336'
    }
    
    console.log(
      `%c[${logEntry.timestamp}] ${logEntry.level.toUpperCase()} ${logEntry.context}: ${message}`,
      `color: ${colors[level] || '#000'}`,
      data
    )
    
    if (process.env.NODE_ENV === 'production') {
      this._sendToLogService(logEntry)
    }
  }

  _sendToLogService(logEntry) {
  }

  debug(message, data = {}) {
    this._log('debug', message, data)
  }

  info(message, data = {}) {
    this._log('info', message, data)
  }

  warn(message, data = {}) {
    this._log('warn', message, data)
  }

  error(message, data = {}) {
    this._log('error', message, data)
  }

  componentLifecycle(componentName, lifecycle, data = {}) {
    this.info(`Component ${lifecycle}`, {
      component: componentName,
      lifecycle,
      ...data
    })
  }

  apiCall(method, url, data = {}) {
    this.info(`API ${method} ${url}`, {
      method,
      url,
      ...data
    })
  }

  apiResponse(method, url, status, responseTime, data = {}) {
    const level = status >= 400 ? 'error' : 'info'
    this._log(level, `API ${method} ${url} - ${status}`, {
      method,
      url,
      status,
      responseTime,
      ...data
    })
  }

  userAction(action, data = {}) {
    this.info(`User action: ${action}`, {
      action,
      ...data
    })
  }

  formSubmission(formName, data = {}) {
    this.info(`Form submission: ${formName}`, {
      form: formName,
      ...data
    })
  }

  navigation(from, to, data = {}) {
    this.info(`Navigation: ${from} → ${to}`, {
      from,
      to,
      ...data
    })
  }
}

const logger = new Logger('mutagen-ui')

export const LoggingPlugin = {
  install(app) {
    app.config.globalProperties.$logger = logger
    
    app.provide('logger', logger)
    
    logger.info('Vue application initialized', {
      version: app.version,
      mode: process.env.NODE_ENV
    })
  }
}

export function useLogger(context = 'component') {
  const componentLogger = new Logger(context)
  
  return {
    logger: componentLogger,
    debug: componentLogger.debug.bind(componentLogger),
    info: componentLogger.info.bind(componentLogger),
    warn: componentLogger.warn.bind(componentLogger),
    error: componentLogger.error.bind(componentLogger),
    componentLifecycle: componentLogger.componentLifecycle.bind(componentLogger),
    apiCall: componentLogger.apiCall.bind(componentLogger),
    apiResponse: componentLogger.apiResponse.bind(componentLogger),
    userAction: componentLogger.userAction.bind(componentLogger),
    formSubmission: componentLogger.formSubmission.bind(componentLogger),
    navigation: componentLogger.navigation.bind(componentLogger)
  }
}

export function setupApiLogging(axiosInstance) {
  axiosInstance.interceptors.request.use(
    (config) => {
      const startTime = Date.now()
      config.metadata = { startTime }
      
      logger.apiCall(config.method?.toUpperCase(), config.url, {
        params: config.params,
        data: config.data
      })
      
      return config
    },
    (error) => {
      logger.error('API request failed', { error: error.message })
      return Promise.reject(error)
    }
  )

  axiosInstance.interceptors.response.use(
    (response) => {
      const responseTime = Date.now() - response.config.metadata.startTime
      
      logger.apiResponse(
        response.config.method?.toUpperCase(),
        response.config.url,
        response.status,
        responseTime,
        {
          data: response.data,
          headers: response.headers
        }
      )
      
      return response
    },
    (error) => {
      const responseTime = error.config?.metadata ? 
        Date.now() - error.config.metadata.startTime : 0
      
      logger.apiResponse(
        error.config?.method?.toUpperCase(),
        error.config?.url,
        error.response?.status || 0,
        responseTime,
        {
          error: error.message,
          response: error.response?.data
        }
      )
      
      return Promise.reject(error)
    }
  )
}

export default logger
