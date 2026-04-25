/**
 * AI Integration JavaScript
 * Handles front-end AI operations with proper error handling, retry logic, and user feedback
 */

const AIConfig = {
    MAX_RETRIES: 3,
    RETRY_DELAY: 2000,
    TIMEOUT: 45000,
    ENDPOINT: '/api/ai/analyze-columns/'
};

class AIErrorHandler {
    static getUserMessage(errorType, error) {
        const messages = {
            'NETWORK_ERROR': 'Network connection failed. Please check your internet connection.',
            'TIMEOUT_ERROR': 'AI analysis is taking too long. Please try again.',
            'RATE_LIMIT_ERROR': 'Too many requests. Please wait a moment and try again.',
            'API_ERROR': 'AI service encountered an error. The system will use standard mapping instead.',
            'VALIDATION_ERROR': 'Could not process the data for AI analysis.',
            'PARSE_ERROR': 'AI returned an unexpected response. Using standard mapping.',
            'SERVER_ERROR': 'AI service is temporarily unavailable. Using standard mapping.',
            'UNKNOWN_ERROR': 'An unexpected error occurred. Please try again.'
        };
        return messages[errorType] || messages['UNKNOWN_ERROR'];
    }

    static displayError(message, type = 'warning') {
        const errorDiv = document.createElement('div');
        errorDiv.className = `ai-error-message ai-error-${type} fixed bottom-4 right-4 max-w-md p-4 rounded-lg shadow-lg z-50 animate-slide-up`;
        
        const bgColors = {
            'error': 'bg-rose-100 dark:bg-rose-900/30 border border-rose-200 dark:border-rose-800 text-rose-800 dark:text-rose-200',
            'warning': 'bg-amber-100 dark:bg-amber-900/30 border border-amber-200 dark:border-amber-800 text-amber-800 dark:text-amber-200',
            'info': 'bg-blue-100 dark:bg-blue-900/30 border border-blue-200 dark:border-blue-800 text-blue-800 dark:text-blue-200'
        };

        errorDiv.className += ` ${bgColors[type] || bgColors.warning}`;
        
        errorDiv.innerHTML = `
            <div class="flex items-start gap-3">
                <i class="ph ph-warning-circle text-xl mt-0.5"></i>
                <div class="flex-1">
                    <p class="text-sm font-medium">${message}</p>
                </div>
                <button onclick="this.parentElement.parentElement.remove()" class="text-current opacity-50 hover:opacity-100">
                    <i class="ph ph-x"></i>
                </button>
            </div>
        `;

        document.body.appendChild(errorDiv);

        setTimeout(() => {
            if (errorDiv.parentElement) {
                errorDiv.remove();
            }
        }, 8000);

        return errorDiv;
    }
}

class LoadingIndicator {
    static show(message = 'AI is analyzing...') {
        let container = document.getElementById('ai-loading-container');
        
        if (!container) {
            container = document.createElement('div');
            container.id = 'ai-loading-container';
            container.className = 'fixed inset-0 bg-slate-900/20 dark:bg-slate-900/40 flex items-center justify-center z-50';
            document.body.appendChild(container);
        }

        container.innerHTML = `
            <div class="bg-white dark:bg-slate-800 rounded-xl shadow-2xl p-6 max-w-sm mx-4 text-center animate-bounce-in">
                <div class="w-16 h-16 mx-auto mb-4 rounded-full bg-gradient-to-br from-indigo-500 to-purple-600 flex items-center justify-center">
                    <i class="ph ph-brain text-white text-3xl animate-pulse"></i>
                </div>
                <p class="text-slate-700 dark:text-slate-200 font-medium" id="ai-loading-message">${message}</p>
                <p class="text-xs text-slate-500 dark:text-slate-400 mt-2">This may take a few seconds</p>
                <div class="mt-4 flex justify-center gap-1">
                    <span class="w-2 h-2 bg-indigo-500 rounded-full animate-bounce" style="animation-delay: 0s;"></span>
                    <span class="w-2 h-2 bg-indigo-500 rounded-full animate-bounce" style="animation-delay: 0.1s;"></span>
                    <span class="w-2 h-2 bg-indigo-500 rounded-full animate-bounce" style="animation-delay: 0.2s;"></span>
                </div>
            </div>
        `;

        container.classList.remove('hidden');
        return container;
    }

    static hide() {
        const container = document.getElementById('ai-loading-container');
        if (container) {
            container.classList.add('hidden');
        }
    }

    static updateMessage(message) {
        const msgElement = document.getElementById('ai-loading-message');
        if (msgElement) {
            msgElement.textContent = message;
        }
    }

    static showInline(elementId, message = 'Analyzing with AI...') {
        const element = document.getElementById(elementId);
        if (!element) return;

        const indicator = document.createElement('div');
        indicator.id = `${elementId}-ai-loading`;
        indicator.className = 'inline-flex items-center gap-2 px-3 py-1.5 bg-indigo-100 dark:bg-indigo-900/30 text-indigo-600 dark:text-indigo-400 rounded-lg text-sm';
        indicator.innerHTML = `
            <i class="ph ph-brain animate-spin"></i>
            <span>${message}</span>
        `;

        element.classList.add('opacity-50');
        element.parentElement.style.position = 'relative';
        element.parentElement.appendChild(indicator);

        return indicator;
    }

    static hideInline(elementId) {
        const indicator = document.getElementById(`${elementId}-ai-loading`);
        if (indicator) {
            indicator.remove();
        }
        const element = document.getElementById(elementId);
        if (element) {
            element.classList.remove('opacity-50');
        }
    }
}

class RetryHandler {
    static async withRetry(operation, options = {}) {
        const maxRetries = options.maxRetries || AIConfig.MAX_RETRIES;
        const retryDelay = options.retryDelay || AIConfig.RETRY_DELAY;
        const onRetry = options.onRetry || (() => {});
        const context = options.context || 'operation';

        let lastError;

        for (let attempt = 0; attempt <= maxRetries; attempt++) {
            try {
                if (attempt > 0) {
                    const delay = retryDelay * Math.pow(2, attempt - 1);
                    onRetry(attempt, maxRetries, delay, context);
                    await new Promise(resolve => setTimeout(resolve, delay));
                }

                const result = await operation();
                return result;

            } catch (error) {
                lastError = error;
                console.warn(`${context} attempt ${attempt + 1} failed:`, error);

                if (attempt < maxRetries && RetryHandler.isRetryable(error)) {
                    continue;
                }
                break;
            }
        }

        throw lastError;
    }

    static isRetryable(error) {
        if (error.status) {
            return [429, 500, 502, 503, 504].includes(error.status);
        }
        if (error.type) {
            return ['NETWORK_ERROR', 'TIMEOUT_ERROR', 'RATE_LIMIT_ERROR', 'SERVER_ERROR'].includes(error.type);
        }
        return true;
    }
}

class AIIntegration {
    static async analyzeColumns(columns, sampleData = [], context = '') {
        const controller = new AbortController();
        const timeoutId = setTimeout(() => controller.abort(), AIConfig.TIMEOUT);

        LoadingIndicator.show('AI is analyzing columns...');

        try {
            const result = await RetryHandler.withRetry(
                async () => {
                    const response = await fetch(AIConfig.ENDPOINT, {
                        method: 'POST',
                        headers: {
                            'Content-Type': 'application/json',
                            'X-CSRFToken': AIIntegration.getCSRFToken(),
                            'X-Requested-With': 'XMLHttpRequest'
                        },
                        body: JSON.stringify({
                            columns: columns,
                            sample_data: sampleData.slice(0, 50),
                            context: context
                        }),
                        signal: controller.signal
                    });

                    if (!response.ok) {
                        const errorData = await response.json().catch(() => ({}));
                        const error = new Error(errorData.error || `HTTP ${response.status}`);
                        error.status = response.status;
                        error.type = AIIntegration.getErrorType(response.status, errorData);
                        throw error;
                    }

                    return response.json();
                },
                {
                    maxRetries: AIConfig.MAX_RETRIES,
                    retryDelay: AIConfig.RETRY_DELAY,
                    context: 'AI column analysis',
                    onRetry: (attempt, max, delay) => {
                        LoadingIndicator.updateMessage(`Retrying... (${attempt}/${max})`);
                    }
                }
            );

            LoadingIndicator.hide();

            if (result.success) {
                AIIntegration.showSuccessMessage(result.retries_used);
                return result;
            } else {
                throw new Error(result.error || 'AI analysis failed');
            }

        } catch (error) {
            LoadingIndicator.hide();
            
            const errorType = error.type || AIIntegration.getErrorTypeFromMessage(error.message);
            const userMessage = AIErrorHandler.getUserMessage(errorType, error);
            
            AIErrorHandler.displayError(userMessage, 'warning');
            
            return {
                success: false,
                error: userMessage,
                error_type: errorType,
                fallback: true
            };

        } finally {
            clearTimeout(timeoutId);
        }
    }

    static getCSRFToken() {
        const csrfInput = document.querySelector('[name=csrfmiddlewaretoken]');
        if (csrfInput) {
            return csrfInput.value;
        }
        const cookies = document.cookie.split(';');
        for (const cookie of cookies) {
            const [name, value] = cookie.trim().split('=');
            if (name === 'csrftoken') {
                return value;
            }
        }
        return '';
    }

    static getErrorType(status, data = {}) {
        if (status === 429) return 'RATE_LIMIT_ERROR';
        if (status === 3003) return 'API_ERROR';
        if (status >= 500) return 'SERVER_ERROR';
        if (status === 400) return 'VALIDATION_ERROR';
        return 'API_ERROR';
    }

    static getErrorTypeFromMessage(message) {
        const msg = message.toLowerCase();
        if (msg.includes('timeout')) return 'TIMEOUT_ERROR';
        if (msg.includes('network') || msg.includes('connection')) return 'NETWORK_ERROR';
        if (msg.includes('rate limit')) return 'RATE_LIMIT_ERROR';
        if (msg.includes('parse')) return 'PARSE_ERROR';
        return 'UNKNOWN_ERROR';
    }

    static showSuccessMessage(retries = 0) {
        const msg = retries > 0 
            ? `AI analysis completed (used fallback after ${retries} retries)`
            : 'AI analysis completed successfully';

        const successDiv = document.createElement('div');
        successDiv.className = 'ai-success-message fixed bottom-4 right-4 max-w-sm p-4 bg-emerald-100 dark:bg-emerald-900/30 border border-emerald-200 dark:border-emerald-800 rounded-lg shadow-lg z-50 animate-slide-up';
        successDiv.innerHTML = `
            <div class="flex items-center gap-3">
                <i class="ph ph-check-circle text-emerald-600 dark:text-emerald-400 text-xl"></i>
                <p class="text-sm text-emerald-800 dark:text-emerald-200">${msg}</p>
            </div>
        `;
        document.body.appendChild(successDiv);

        setTimeout(() => {
            if (successDiv.parentElement) {
                successDiv.remove();
            }
        }, 5000);
    }

    static enableAIButton(buttonId, columns, sampleData) {
        const button = document.getElementById(buttonId);
        if (!button) return;

        button.addEventListener('click', async (e) => {
            e.preventDefault();
            button.disabled = true;
            button.classList.add('opacity-50', 'cursor-not-allowed');

            try {
                const result = await AIIntegration.analyzeColumns(columns, sampleData);

                if (result.success && result.mapping) {
                    AIIntegration.applyMapping(result.mapping);
                } else if (result.fallback) {
                    console.log('AI failed, user can still use standard mapping');
                }

            } catch (error) {
                console.error('AI analysis error:', error);
                AIErrorHandler.displayError('AI analysis failed. Please try again or use manual mapping.', 'error');
            } finally {
                button.disabled = false;
                button.classList.remove('opacity-50', 'cursor-not-allowed');
            }
        });
    }

    static applyMapping(mapping) {
        const fieldMap = {
            'issue_id': 'map_issue_id',
            'component_name': 'map_component_name',
            'issue_message': 'map_issue_message',
            'mcm_comment': 'map_mcm_comment'
        };

        let appliedCount = 0;

        for (const [standardName, columnName] of Object.entries(mapping)) {
            const selectId = fieldMap[standardName];
            if (selectId) {
                const select = document.querySelector(`[name=${selectId}]`);
                if (select && select.querySelector(`option[value="${columnName}"]`)) {
                    select.value = columnName;
                    appliedCount++;
                }
            }
        }

        if (typeof window.updateMappingStatus === 'function') {
            window.updateMappingStatus();
        }

        if (appliedCount > 0) {
            AIErrorHandler.displayError(`AI mapped ${appliedCount} columns automatically. Please review and submit.`, 'info');
        }
    }
}

window.AIIntegration = AIIntegration;
window.AIErrorHandler = AIErrorHandler;
window.LoadingIndicator = LoadingIndicator;
window.RetryHandler = RetryHandler;
window.AIConfig = AIConfig;
