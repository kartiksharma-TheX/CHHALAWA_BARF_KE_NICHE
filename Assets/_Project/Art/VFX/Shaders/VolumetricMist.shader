// Chhalawa/VFX/VolumetricMist — URP-safe soft depth-faded mist sheets + raymarched height fog.
// Explicitly an approximation: no HDRP volumetric fog. Costs are bounded by _MaxSteps and the layer count.
Shader "Chhalawa/VFX/VolumetricMist"
{
    Properties
    {
        [MainColor] _BaseColor ("Mist Colour", Color) = (0.78, 0.83, 0.9, 1)
        _Density ("Density", Range(0, 4)) = 0.65
        _HeightFalloff ("Height Falloff", Range(0.01, 2)) = 0.22
        _HeightBase ("Height Base (world Y)", Float) = 0.0
        _NoiseTex ("Noise (RGBA)", 2D) = "white" {}
        _NoiseScale ("Noise Scale", Range(0.01, 4)) = 0.35
        _NoiseSpeed ("Noise Scroll", Range(0, 2)) = 0.06
        _MaxSteps ("Raymarch Steps", Range(2, 16)) = 8
        _MistBlend ("Depth Blend", Range(0.01, 4)) = 0.65
        _WindStrength ("Wind", Range(0, 2)) = 0.4
    }

    SubShader
    {
        Tags
        {
            "RenderType" = "Transparent"
            "RenderPipeline" = "UniversalPipeline"
            "Queue" = "Transparent-50"
            "IgnoreProjector" = "True"
        }

        Pass
        {
            Name "MistSheet"
            Tags { "LightMode" = "UniversalForward" }

            Blend SrcAlpha OneMinusSrcAlpha
            ZWrite Off
            Cull Off

            HLSLPROGRAM
            #pragma target 3.5
            #pragma vertex MistVertex
            #pragma fragment MistFragment
            #pragma multi_compile_fog
            #pragma multi_compile_instancing

            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/DeclareDepthTexture.hlsl"

            TEXTURE2D(_NoiseTex); SAMPLER(sampler_NoiseTex);

            CBUFFER_START(UnityPerMaterial)
                float4 _BaseColor;
                float4 _NoiseTex_ST;
                float _Density;
                float _HeightFalloff;
                float _HeightBase;
                float _NoiseScale;
                float _NoiseSpeed;
                float _MaxSteps;
                float _MistBlend;
                float _WindStrength;
            CBUFFER_END

            float _WindIntensity;
            float4 _WindDirection;

            struct Attributes
            {
                float4 positionOS : POSITION;
                float2 uv : TEXCOORD0;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct Varyings
            {
                float4 positionCS : SV_POSITION;
                float2 uv : TEXCOORD0;
                float3 positionWS : TEXCOORD1;
                float4 screenPos : TEXCOORD2;
                float fogFactor : TEXCOORD3;
                UNITY_VERTEX_INPUT_INSTANCE_ID
                UNITY_VERTEX_OUTPUT_STEREO
            };

            Varyings MistVertex(Attributes input)
            {
                Varyings output = (Varyings)0;
                UNITY_SETUP_INSTANCE_ID(input);
                UNITY_TRANSFER_INSTANCE_ID(input, output);
                UNITY_INITIALIZE_VERTEX_OUTPUT_STEREO(output);

                VertexPositionInputs positions = GetVertexPositionInputs(input.positionOS.xyz);
                output.positionWS = positions.positionWS;
                output.positionCS = positions.positionCS;
                output.screenPos = ComputeScreenPos(positions.positionCS);
                output.uv = TRANSFORM_TEX(input.uv, _NoiseTex);
                output.fogFactor = ComputeFogFactor(positions.positionCS.z);
                return output;
            }

            // Analytic height fog integrated along the view ray — no texture fetches in the loop.
            float IntegrateHeightFog(float3 rayOrigin, float3 rayDirection, float rayLength, int steps)
            {
                float stepLength = rayLength / steps;
                float accumulated = 0;
                for (int i = 0; i < steps; i++)
                {
                    float t = (i + 0.5) * stepLength;
                    float3 samplePosition = rayOrigin + rayDirection * t;
                    float height = saturate((samplePosition.y - _HeightBase) * _HeightFalloff);
                    accumulated += exp(-height * 3.0) * stepLength;
                }
                return accumulated * _Density;
            }

            half4 MistFragment(Varyings input) : SV_Target
            {
                UNITY_SETUP_INSTANCE_ID(input);

                float2 screenUv = input.screenPos.xy / max(1e-5, input.screenPos.w);
                float sceneDepth = LinearEyeDepth(SampleSceneDepth(screenUv), _ZBufferParams);
                float fragmentDepth = LinearEyeDepth(input.positionCS.z, _ZBufferParams);

                // Soft depth fade — no hard intersection lines between mist planes and geometry.
                float depthDelta = saturate((sceneDepth - fragmentDepth) / _MistBlend);

                float3 cameraPosition = GetCameraPositionWS();
                float3 rayDirection = normalize(input.positionWS - cameraPosition);
                float rayLength = min(sceneDepth, 60.0) / max(0.2, dot(rayDirection, -normalize(GetCameraForward())));

                int steps = (int)clamp(_MaxSteps, 2, 16);
                float fog = IntegrateHeightFog(cameraPosition, rayDirection, rayLength, steps);

                float2 noiseUv = input.uv + _Time.y * _NoiseSpeed * _WindDirection.xz;
                float noise = SAMPLE_TEXTURE2D(_NoiseTex, sampler_NoiseTex, noiseUv * _NoiseScale).r;
                noise = lerp(1.0, noise + 0.5, saturate(_WindIntensity * _WindStrength));

                float alpha = saturate(fog * depthDelta * noise);
                half3 color = _BaseColor.rgb;
                color = MixFog(color, input.fogFactor);
                return half4(color, alpha * _BaseColor.a);
            }
            ENDHLSL
        }
    }

    Fallback Off
}
