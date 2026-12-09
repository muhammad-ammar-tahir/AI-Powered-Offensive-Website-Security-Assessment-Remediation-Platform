import { useCallback, useRef, useState } from 'react'
import { Navigate, useNavigate, useParams } from 'react-router-dom'

import { Step1Details } from '@/features/projects/wizard/Step1Details'
import { Step2Scope } from '@/features/projects/wizard/Step2Scope'
import { Step3Config } from '@/features/projects/wizard/Step3Config'
import { Step4Review } from '@/features/projects/wizard/Step4Review'
import { WizardShell } from '@/features/projects/wizard/WizardShell'
import { WizardProvider, type WizardStepSlug } from '@/features/projects/wizard/wizard-context'

const VALID_STEPS: WizardStepSlug[] = ['details', 'scope', 'config', 'review']

function WizardContent({ currentStep }: { currentStep: WizardStepSlug }) {
  const navigate = useNavigate()
  const [canContinue, setCanContinue] = useState(false)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const submitHandlerRef = useRef<(() => Promise<boolean>) | null>(null)

  const registerSubmitHandler = useCallback((handler: () => Promise<boolean>) => {
    submitHandlerRef.current = handler
  }, [])

  const handleBack = () => {
    if (currentStep === 'details') navigate('/projects')
    else if (currentStep === 'scope') navigate('/projects/new/details')
    else if (currentStep === 'config') navigate('/projects/new/scope')
    else navigate('/projects/new/config')
  }

  const handleContinue = async () => {
    if (currentStep === 'details' || currentStep === 'scope' || currentStep === 'config') {
      if (!submitHandlerRef.current) return
      setIsSubmitting(true)
      try {
        const accepted = await submitHandlerRef.current()
        if (!accepted) return
        if (currentStep === 'details') navigate('/projects/new/scope')
        else if (currentStep === 'scope') navigate('/projects/new/config')
        else navigate('/projects/new/review')
      } finally {
        setIsSubmitting(false)
      }
    }
  }

  return (
    <WizardShell
      currentStep={currentStep}
      canContinue={canContinue}
      isSubmitting={isSubmitting}
      hideContinue={currentStep === 'review'}
      onBack={handleBack}
      onContinue={() => void handleContinue()}
    >
      {currentStep === 'details' ? (
        <Step1Details
          onValidityChange={setCanContinue}
          registerSubmitHandler={registerSubmitHandler}
        />
      ) : currentStep === 'scope' ? (
        <Step2Scope
          onValidityChange={setCanContinue}
          registerSubmitHandler={registerSubmitHandler}
        />
      ) : currentStep === 'config' ? (
        <Step3Config
          onValidityChange={setCanContinue}
          registerSubmitHandler={registerSubmitHandler}
        />
      ) : (
        <Step4Review />
      )}
    </WizardShell>
  )
}

export function RegisterProjectWizardPage() {
  const { step } = useParams<{ step: string }>()
  if (!step || !VALID_STEPS.includes(step as WizardStepSlug)) {
    return <Navigate to="/projects/new/details" replace />
  }

  return (
    <WizardProvider>
      <WizardContent currentStep={step as WizardStepSlug} />
    </WizardProvider>
  )
}
