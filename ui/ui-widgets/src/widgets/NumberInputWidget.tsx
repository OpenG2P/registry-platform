import React, { useMemo, useCallback, useState, useEffect } from 'react';
import { tSchema } from '../utils/tSchema';
import { useWidgetContext } from '../components/WidgetProvider';
import { useBaseWidget } from '../hooks/useBaseWidget';
import { BaseWidgetConfig } from '../types';
import { WidgetFieldLabel } from '../components/WidgetFieldLabel';
import { owtFieldInputClass } from '../theme';
import {
  formatNumber,
  parseNumber,
  applyDecimalPrecision,
  isAllowedKey,
  getFormattedNumberLength,
  normalizeNumericDefault,
} from '../utils/numberInput';

interface NumberInputWidgetProps {
  config: BaseWidgetConfig;
}

export const NumberInputWidget = ({ config }: NumberInputWidgetProps) => {
  const resolvedConfig = useMemo(() => {
    const rawDefault = config['widget-data-default'];
    if (rawDefault === undefined) {
      return config;
    }

    const normalizedDefault = normalizeNumericDefault(rawDefault, config['widget-data-format']);
    if (normalizedDefault === undefined || normalizedDefault === rawDefault) {
      return config;
    }

    return { ...config, 'widget-data-default': normalizedDefault };
  }, [config]);

  const {
    value,
    formattedValue,
    error,
    touched,
    isEnabled,
    isRequired,
    onChange,
    onBlur,
    config: widgetConfig,
  } = useBaseWidget({ config: resolvedConfig });

  const { t } = useWidgetContext();

  const formatConfig = widgetConfig['widget-data-format'];
  const validationConfig = widgetConfig['widget-data-validation'];
  const formatOnBlur = formatConfig?.formatOnBlur !== false; // Default to true

  const [rawInputValue, setRawInputValue] = useState<string>('');
  const [isFocused, setIsFocused] = useState<boolean>(false);

  useEffect(() => {
    if (!isFocused && value !== null && value !== undefined) {
      const numValue = typeof value === 'number' ? value : parseFloat(String(value));
      if (!isNaN(numValue)) {
        setRawInputValue(formatNumber(numValue, formatConfig));
      } else {
        setRawInputValue('');
      }
    }
  }, [value, formatConfig, isFocused]);

  const getNumericValue = useCallback((): number | null => {
    if (value === null || value === undefined || value === '') {
      return null;
    }
    const numValue = typeof value === 'number' ? value : parseFloat(String(value));
    return isNaN(numValue) ? null : numValue;
  }, [value]);

  const handleChange = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    const inputValue = e.target.value;

    const parsed = parseNumber(inputValue, formatConfig);

    setRawInputValue(inputValue);

    if (parsed === null) {
      if (inputValue === '' || inputValue === '-' || inputValue === '.') {
        onChange(null);
      }
      return;
    }

    const precisionApplied = applyDecimalPrecision(parsed, formatConfig);
    onChange(precisionApplied);
  }, [formatConfig, onChange]);

  const handleBlur = useCallback(() => {
    setIsFocused(false);

    const numValue = getNumericValue();

    if (numValue !== null) {
      const precisionApplied = applyDecimalPrecision(numValue, formatConfig);

      if (formatOnBlur) {
        const formatted = formatNumber(precisionApplied, formatConfig);
        setRawInputValue(formatted);
        onChange(precisionApplied);
      } else {
        setRawInputValue(String(precisionApplied));
        onChange(precisionApplied);
      }
    } else {
      setRawInputValue('');
    }

    onBlur();
  }, [formatConfig, formatOnBlur, getNumericValue, onChange, onBlur]);

  const handleFocus = useCallback(() => {
    setIsFocused(true);
    const numValue = getNumericValue();
    if (numValue !== null) {
      setRawInputValue(String(numValue));
    }
  }, [getNumericValue]);

  const handleKeyDown = useCallback((e: React.KeyboardEvent<HTMLInputElement>) => {
    const key = e.key;
    const currentValue = (e.target as HTMLInputElement).value;

    if (isAllowedKey(key, formatConfig, currentValue, e)) {
      return; // Allow the key
    }

    e.preventDefault();
  }, [formatConfig]);

  const displayValue = useMemo(() => {
    if (isFocused) {
      return rawInputValue;
    }

    if (formattedValue !== undefined && formattedValue !== value) {
      return String(formattedValue);
    }

    const numValue = getNumericValue();
    if (numValue !== null) {
      return formatNumber(numValue, formatConfig);
    }

    return rawInputValue || '';
  }, [isFocused, rawInputValue, formatConfig, getNumericValue, formattedValue, value]);

  const textAlignClass = useMemo(() => {
    const align = formatConfig?.textAlign || 'left';
    return align === 'left' ? 'text-left' : 'text-right';
  }, [formatConfig?.textAlign]);

  const maxLength = validationConfig?.maxLength;
  const currentLength = useMemo(() => {
    return getFormattedNumberLength(getNumericValue(), formatConfig);
  }, [getNumericValue, formatConfig]);

  const placeholder = useMemo(() => {
    const hasValue = displayValue && displayValue.toString().trim().length > 0;
    const placeholderText = tSchema(t, widgetConfig['widget-data-placeholder']);
    return hasValue ? undefined : placeholderText;
  }, [displayValue, widgetConfig, t]);

  if (widgetConfig['widget-readonly']) {
    const label = tSchema(t, widgetConfig['widget-label']);
    const numValue = getNumericValue();
    const display = numValue !== null ? formatNumber(numValue, formatConfig) : '';

    return (
      <div className="mb-[10px] NumberDisplayWidget flex flex-col sm:flex-row sm:items-start">
        {label && (
          <div className="text-base owt-field-label font-medium md:min-w-[120px] sm:pr-4 mb-1 sm:mb-0" style={{ fontFamily: 'Roboto, sans-serif' }} title={label}>
            {label}:
          </div>
        )}
        <div className="flex-1">
          {/* Read-only values line up with the other values: textAlign applies to the input only. */}
          <div className="text-base owt-text font-medium" title={String(display ?? '')}>
            {display}
          </div>
          
        </div>
      </div>
    );
  }

  return (
    <div className="mb-[10px]">
      <div className="flex flex-col sm:flex-row sm:items-start">
        <WidgetFieldLabel
          className="text-base font-medium owt-field-label md:min-w-[120px] sm:pr-4 sm:pt-1 mb-1 sm:mb-0"
          label={tSchema(t, widgetConfig['widget-label'])}
          required={isRequired}
        />
        <div className="flex-1 min-w-0">
          <div className="flex items-center justify-between mb-1">
            <input
              type="text"
              inputMode="decimal"
              value={displayValue}
              onChange={handleChange}
              onBlur={handleBlur}
              onFocus={handleFocus}
              onKeyDown={handleKeyDown}
              disabled={!isEnabled || widgetConfig['widget-readonly']}
              placeholder={placeholder}
              maxLength={maxLength}
              className={owtFieldInputClass({
                error: (touched && error.length > 0) || (widgetConfig['widget-required'] && (value === null || value === undefined || value === '')),
                disabled: !isEnabled || widgetConfig['widget-readonly'],
                className: `w-full sm:w-[180px] max-w-full h-[30px] px-3 owt-shadow-sm ${textAlignClass}`,
              })}
              style={{ borderRadius: '10px' }}
              title={tSchema(t, widgetConfig['widget-data-tooltip'])}
            />
            {maxLength && (
              <span className={`text-xs ml-2 flex-shrink-0 ${currentLength > maxLength
                  ? 'owt-field-error'
                  : 'owt-field-help'
                }`}>
                {currentLength} / {maxLength}
              </span>
            )}
          </div>
          {touched && error.length > 0 && (
            <p className="owt-field-error text-sm mt-1">{error[0]}</p>
          )}
          
        </div>
      </div>
    </div>
  );
};
