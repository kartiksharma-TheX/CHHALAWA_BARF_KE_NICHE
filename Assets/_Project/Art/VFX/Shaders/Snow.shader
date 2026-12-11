// Chhalawa/Environment/Snow — PBR snow surface with footprint compression and accumulation.
// URP 17.3.0. Lit shader, SRP Batcher compatible, no HDRP-only features.
Shader "Chhalawa/Environment/Snow"
{
    Properties
    {
        [Header(Surface)]
        _BaseColor ("Snow Albedo", Color) = (0.94, 0.96, 0.99, 1)
        _BaseMap ("Snow Albedo (R)", 2D) = "white" {}
        _NormalMap ("Packed Normal", 2D) = "bump" {}
        _NormalScale ("Normal Strength", Range(0, 2)) = 1
        _Roughness ("Roughness", Range(0, 1)) = 0.82
        _Smoothness ("Smoothness (ice patches)", Range(0, 1)) = 0.12
        _OcclusionStrength ("Occlusion", Range(0, 1)) = 1

        [Header(Sparkle)]
        _SparkleIntensity ("Sparkle", Range(0, 2)) = 0.35
        _SparkleScale ("Sparkle Scale", Range(1, 400)) = 120

        [Header(Deformation)]
        _FootprintMap ("Footprint Map (global)", 2D) = "black" {}
        _DeformationStrength ("Deformation Strength", Range(0, 1)) = 0.8
        _DeformationNormalStrength ("Compression Normal", Range(0, 3)) = 1.4
        _FootprintTint ("Compressed Snow Tint", Color) = (0.62, 0.68, 0.76, 1)

        [Header(Subsurface)]
        _SubsurfaceColor ("Subsurface Tint", Color) = (0.62, 0.74, 0.92, 1)
        _SubsurfaceStrength ("Subsurface Strength", Range(0, 1)) = 0.35

        [Header(Wind)]
        _WindSweep ("Wind Sweep", Range(0, 1)) = 0.25
        _SnowDepth ("Local Snow Depth", Range(0, 1)) = 1

        [Header(Rendering)]
        _Cull ("Cull", Float) = 2
        [Toggle(_RECEIVE_SHADOWS_OFF)] _ReceiveShadowsOff ("Disable Shadows", Float) = 0
    }

    SubShader
    {
        Tags
        {
            "RenderType" = "Opaque"
            "RenderPipeline" = "UniversalPipeline"
            "Queue" = "Geometry"
        }

        HLSLINCLUDE
        #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
        ENDHLSL

        Pass
        {
            Name "ForwardLit"
            Tags { "LightMode" = "UniversalForward" }

            Blend One Zero
            ZWrite On
            Cull [_Cull]

            HLSLPROGRAM
            #pragma target 3.5
            #pragma vertex SnowVertex
            #pragma fragment SnowFragment
            #pragma multi_compile _ _MAIN_LIGHT_SHADOWS _MAIN_LIGHT_SHADOWS_CASCADE _MAIN_LIGHT_SHADOWS_SCREEN
            #pragma multi_compile _ _ADDITIONAL_LIGHTS_VERTEX _ADDITIONAL_LIGHTS
            #pragma multi_compile_fragment _ _ADDITIONAL_LIGHT_SHADOWS
            #pragma multi_compile_fragment _ _SHADOWS_SOFT
            #pragma multi_compile_fragment _ _SCREEN_SPACE_OCCLUSION
            #pragma multi_compile_fog
            #pragma multi_compile_instancing

            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Lighting.hlsl"

            TEXTURE2D(_BaseMap);        SAMPLER(sampler_BaseMap);
            TEXTURE2D(_NormalMap);      SAMPLER(sampler_NormalMap);
            TEXTURE2D(_FootprintMap);   SAMPLER(sampler_FootprintMap);

            CBUFFER_START(UnityPerMaterial)
                float4 _BaseMap_ST;
                float4 _BaseColor;
                float4 _FootprintTint;
                float4 _SubsurfaceColor;
                float4 _SnowCoverageCenter;
                float _SnowCoverageSize;
                float _NormalScale;
                float _Roughness;
                float _Smoothness;
                float _OcclusionStrength;
                float _SparkleIntensity;
                float _SparkleScale;
                float _DeformationStrength;
                float _DeformationNormalStrength;
                float _SubsurfaceStrength;
                float _WindSweep;
                float _SnowDepth;
                float _Cull;
            CBUFFER_END

            // Global weather state written by WeatherSystem.
            float _SnowAccumulation;
            float _WindIntensity;
            float4 _WindDirection;

            struct Attributes
            {
                float4 positionOS : POSITION;
                float3 normalOS : NORMAL;
                float4 tangentOS : TANGENT;
                float2 uv : TEXCOORD0;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct Varyings
            {
                float4 positionCS : SV_POSITION;
                float2 uv : TEXCOORD0;
                float3 positionWS : TEXCOORD1;
                float3 normalWS : TEXCOORD2;
                float4 tangentWS : TEXCOORD3;
                float fogFactor : TEXCOORD4;
                UNITY_VERTEX_INPUT_INSTANCE_ID
                UNITY_VERTEX_OUTPUT_STEREO
            };

            inline float2 FootprintUV(float3 positionWS)
            {
                float2 uv = (positionWS.xz - _SnowCoverageCenter.xz) / max(1e-4, _SnowCoverageSize) + 0.5;
                return uv;
            }

            Varyings SnowVertex(Attributes input)
            {
                Varyings output = (Varyings)0;
                UNITY_SETUP_INSTANCE_ID(input);
                UNITY_TRANSFER_INSTANCE_ID(input, output);
                UNITY_INITIALIZE_VERTEX_OUTPUT_STEREO(output);

                VertexPositionInputs positions = GetVertexPositionInputs(input.positionOS.xyz);
                VertexNormalInputs normals = GetVertexNormalInputs(input.normalOS, input.tangentOS);

                // Accumulated snow lifts the surface slightly and rounds the normal toward world up.
                float accumulation = saturate(_SnowAccumulation * _SnowDepth);
                float3 worldPosition = positions.positionWS;
                float3 normalWS = lerp(normals.normalWS, float3(0, 1, 0), accumulation * 0.35);
                worldPosition.y += accumulation * 0.035;

                output.positionWS = worldPosition;
                output.positionCS = TransformWorldToHClip(worldPosition);
                output.uv = TRANSFORM_TEX(input.uv, _BaseMap);
                output.normalWS = normalWS;
                output.tangentWS = float4(normals.tangentWS, input.tangentOS.w);
                output.fogFactor = ComputeFogFactor(output.positionCS.z);
                return output;
            }

            float4 SnowFragment(Varyings input) : SV_Target
            {
                UNITY_SETUP_INSTANCE_ID(input);

                float4 albedoSample = SAMPLE_TEXTURE2D(_BaseMap, sampler_BaseMap, input.uv);
                float3 albedo = albedoSample.rgb * _BaseColor.rgb;

                // ── Footprint deformation ────────────────────────────────────────────────
                float2 footUv = FootprintUV(input.positionWS);
                float footprint = SAMPLE_TEXTURE2D(_FootprintMap, sampler_FootprintMap, footUv).r;
                footprint *= saturate(_DeformationStrength);

                // Dy/dx of the footprint field gives a compressed-snow normal (cheap, no heightmap).
                float texel = 1.0 / 1024.0;
                float footprintX = SAMPLE_TEXTURE2D(_FootprintMap, sampler_FootprintMap, footUv + float2(texel, 0)).r;
                float footprintY = SAMPLE_TEXTURE2D(_FootprintMap, sampler_FootprintMap, footUv + float2(0, texel)).r;
                float2 slope = float2(footprint - footprintX, footprint - footprintY) * _DeformationNormalStrength * 24.0;

                float3 normalWS = normalize(input.normalWS);
                float3 tangentWS = normalize(input.tangentWS.xyz);
                float3 bitangentWS = cross(normalWS, tangentWS) * input.tangentWS.w;
                float3 normalSample = UnpackNormalScale(
                    SAMPLE_TEXTURE2D(_NormalMap, sampler_NormalMap, input.uv * 3.0), _NormalScale);
                normalWS = normalize(normalWS + tangentWS * normalSample.x + bitangentWS * normalSample.y);
                normalWS = normalize(normalWS + tangentWS * slope.x + bitangentWS * slope.y);

                // Compressed snow is denser and slightly blue-grey.
                albedo = lerp(albedo, _FootprintTint.rgb, footprint * 0.75);
                float roughness = saturate(lerp(_Roughness, _Roughness * 0.72, footprint));
                float smoothness = saturate(_Smoothness + footprint * 0.12);

                // ── Sparkle: high-frequency glitter that fades with view distance ───────
                float2 sparkleUv = input.uv * _SparkleScale;
                float noise = frac(sin(dot(sparkleUv, float2(12.9898, 78.233))) * 43758.5453);
                float distanceFade = saturate(1.0 - length(input.positionWS - GetCameraPositionWS()) * 0.02);
                float sparkle = step(0.995, noise) * _SparkleIntensity * distanceFade;
                albedo += sparkle * 0.6;

                SurfaceData surface = (SurfaceData)0;
                surface.albedo = albedo;
                surface.metallic = 0;
                surface.specular = 0.2;
                surface.smoothness = smoothness;
                surface.normalTS = float3(0, 0, 1);
                surface.occlusion = lerp(1.0, albedoSample.r, _OcclusionStrength);
                surface.alpha = 1;
                surface.clearCoatMask = 0;
                surface.clearCoatSmoothness = 0;

                InputData lighting = (InputData)0;
                lighting.positionWS = input.positionWS;
                lighting.normalWS = normalWS;
                lighting.viewDirectionWS = GetWorldSpaceNormalizeViewDir(input.positionWS);
                lighting.shadowCoord = TransformWorldToShadowCoord(input.positionWS);
                lighting.fogCoord = input.fogFactor;
                lighting.bakedGI = SampleSH(normalWS);
                lighting.shadowMask = half4(1, 1, 1, 1);

                float4 color = UniversalFragmentPBR(lighting, surface);

                // Cheap subsurface: cold blue bounce on snow lit from behind.
                Light mainLight = GetMainLight(lighting.shadowCoord);
                float backlight = saturate(dot(-lighting.viewDirectionWS, mainLight.direction));
                color.rgb += _SubsurfaceColor.rgb * backlight * _SubsurfaceStrength * 0.35;

                color.rgb = MixFog(color.rgb, lighting.fogCoord);
                return color;
            }
            ENDHLSL
        }

        Pass
        {
            Name "ShadowCaster"
            Tags { "LightMode" = "ShadowCaster" }
            ZWrite On
            ZTest LEqual
            ColorMask 0
            Cull [_Cull]

            HLSLPROGRAM
            #pragma target 3.5
            #pragma vertex ShadowVertex
            #pragma fragment ShadowFragment
            #pragma multi_compile_instancing
            #include "Packages/com.unity.render-pipelines.universal/Shaders/ShadowCasterPass.hlsl"

            // ShadowCasterPass.hlsl declares its own Attributes/Varyings structs.
            Varyings ShadowVertex(Attributes input) { return ShadowPassVertex(input); }
            half4 ShadowFragment(Varyings input) : SV_Target { return 0; }
            ENDHLSL
        }

        Pass
        {
            Name "DepthOnly"
            Tags { "LightMode" = "DepthOnly" }
            ZWrite On
            ColorMask R
            Cull [_Cull]

            HLSLPROGRAM
            #pragma target 3.5
            #pragma vertex DepthVertex
            #pragma fragment DepthFragment
            #include "Packages/com.unity.render-pipelines.universal/Shaders/DepthOnlyPass.hlsl"

            Varyings DepthVertex(Attributes input) { return DepthOnlyVertex(input); }
            half4 DepthFragment(Varyings input) : SV_Target { return 0; }
            ENDHLSL
        }
    }

    Fallback "Universal Render Pipeline/Lit"
}
